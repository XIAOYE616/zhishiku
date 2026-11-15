"""Opt-in local integration check; uses a temporary conversation and removes its data."""
import asyncio
import json
import sys
import time
import wave
from pathlib import Path
from uuid import uuid4
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import httpx
import websockets
from sqlalchemy import delete
from models.chat import Conversation, Message
from models.device_terminal import VoiceTurn, TerminalState
from config.database import AsyncSessionLocal, async_engine
from services.device_bridge import load_device_config
from services.terminal_speech import ROOT, synthesize
from services.conversation_lock import conversation_lease
from utils.jwt import create_access_token


async def main():
    async_engine.echo = False
    config = load_device_config()
    headers = {'X-Device-Key': config['token']}
    base = 'http://127.0.0.1:8005/api/device'
    cid = None
    original = None
    document_id = None
    rag = '--rag' in sys.argv
    web = '--web' in sys.argv
    async with httpx.AsyncClient(trust_env=False, timeout=130) as client:
        try:
            assert (await client.get(base+'/terminal')).status_code == 401
            terminal = (await client.get(base+'/terminal', headers=headers)).json()
            original = terminal['conversation_id']
            assert terminal['autoplay'] is False and terminal['asr_ready'] is True
            conversation = await client.post(base+'/conversations', headers=headers, json={'title': '终端自动验收 '+uuid4().hex[:8]})
            conversation.raise_for_status(); cid=conversation.json()['id']
            web_headers={'Authorization':'Bearer '+create_access_token({'sub':str(config['user_id'])})}
            fixture = ROOT/'pipeline-check.wav'
            if web:
                fixture=ROOT/'pipeline-check-web.wav'
                await asyncio.to_thread(synthesize,'请联网搜索最近一周的科技新闻，简单介绍两条并注明来源。',fixture)
            if rag:
                marker=uuid4().hex[:8]
                content=f'桌面终端验收资料{marker}。星河计划的项目负责人是陈小明，验收地点是图书馆三楼，验收口令是蓝色松果。'
                upload=await client.post('http://127.0.0.1:8002/api/knowledge/upload',headers=web_headers,files={'file':(f'terminal-check-{marker}.txt',content.encode('utf-8'),'text/plain')})
                upload.raise_for_status();document_id=upload.json()['document_id'];task_id=upload.json()['task_id']
                for _ in range(150):
                    task=(await client.get(f'http://127.0.0.1:8002/api/knowledge/tasks/{task_id}',headers=web_headers)).json()
                    if task['status'] in ('completed','failed'):break
                    await asyncio.sleep(1)
                assert task['status']=='completed',task
                fixture=ROOT/'pipeline-check-rag.wav'
                await asyncio.to_thread(synthesize,'根据知识库，星河计划的项目负责人是谁，验收地点和口令是什么？',fixture)
            async with conversation_lease(config['user_id'],cid):
                for suffix in ('','/stream'):
                    busy=await client.post('http://127.0.0.1:8002/api/chat'+suffix,headers=web_headers,json={'conversation_id':cid,'message':'会话互斥测试'})
                    assert busy.status_code==409,busy.text
            request_id=str(uuid4())
            start={'type':'start','request_id':request_id,'conversation_id':cid,'audio':{'rate':16000,'bits':16,'channels':1}}
            with wave.open(str(fixture)) as audio:
                pcm=audio.readframes(audio.getnframes())
            seen=[]
            async with websockets.connect('ws://127.0.0.1:8005/api/device/voice',additional_headers=headers, max_size=100000, open_timeout=10) as ws:
                await ws.send(json.dumps(start)); assert json.loads(await ws.recv())['type']=='ready'
                for offset in range(0,len(pcm),640): await ws.send(pcm[offset:offset+640])
                await ws.send(json.dumps({'type':'end','request_id':request_id}))
                while True:
                    event=json.loads(await asyncio.wait_for(ws.recv(),200))
                    seen.append(event['type'])
                    if event['type']=='done': break
            assert event['status']=='completed',event
            assert event['transcript'] and event['answer']
            if web:
                assert any(s.get('source_type')=='web' and s.get('url') for s in event['sources']),event
            if rag:
                assert any(s.get('document_id')==document_id for s in event['sources']),event
                assert '陈小明' in event['answer'] and '蓝色松果' in event['answer'],event
            assert 'delta' in seen
            messages=(await client.get(f'{base}/conversations/{cid}/messages',headers=headers)).json()['items']
            assert [m['role'] for m in messages]==['user','assistant']
            # Duplicate start after completion returns the saved request, never a second message.
            async with websockets.connect('ws://127.0.0.1:8005/api/device/voice',additional_headers=headers) as ws:
                await ws.send(json.dumps(start)); assert json.loads(await ws.recv())['type']=='resume'
            repeated=(await client.get(f'{base}/conversations/{cid}/messages',headers=headers)).json()['items']
            assert len(repeated)==2
            web_history=await client.get(f'http://127.0.0.1:8002/api/conversations/{cid}/messages',headers=web_headers)
            web_history.raise_for_status();assert len(web_history.json()['data'])==2
            if rag:assert any(s.get('document_id')==document_id for s in web_history.json()['data'][-1]['sources'])
            continued=await client.post('http://127.0.0.1:8002/api/chat/stream',headers=web_headers,json={'conversation_id':cid,'message':'请用一句话重复我刚才的问题。'})
            continued.raise_for_status();assert continued.text.strip()
            assert len((await client.get(f'{base}/conversations/{cid}/messages',headers=headers)).json()['items'])==4
            # No TTS was generated by completing the answer.
            assert not (ROOT/f'{request_id}.wav').exists()
            audio_reply=await client.post(f'{base}/turns/{request_id}/speech?wait=false',headers=headers)
            while audio_reply.status_code==202:
                await asyncio.sleep(.3)
                audio_reply=await client.post(f'{base}/turns/{request_id}/speech?wait=false',headers=headers)
            audio_reply.raise_for_status(); url='http://127.0.0.1:8005'+audio_reply.json()['url']
            wav=await client.get(url); assert wav.status_code==200 and wav.content[:4]==b'RIFF'
            ranged=await client.get(url,headers={'Range':'bytes=0-43'}); assert ranged.status_code==206 and len(ranged.content)==44
            invalid=await client.get(url.replace('signature=','signature=invalid')); assert invalid.status_code==403
            # Empty and over-limit recordings fail without inserting messages.
            for mode in ('empty','oversize','disconnect'):
                start['request_id']=str(uuid4())
                async with websockets.connect('ws://127.0.0.1:8005/api/device/voice',additional_headers=headers) as ws:
                    await ws.send(json.dumps(start));assert json.loads(await ws.recv())['type']=='ready'
                    if mode=='oversize':await ws.send(b'\0'*16385)
                    elif mode=='disconnect': pass
                    else: await ws.send(json.dumps({'type':'end','request_id':start['request_id']}))
                    if mode!='disconnect':assert json.loads(await ws.recv())['type']=='error'
                await asyncio.sleep(.2)
                recovered=(await client.get(base+'/turns/'+start['request_id'],headers=headers)).json()
                assert recovered['status']=='failed',recovered
            print(json.dumps({'passed':True,'rag_upload_citation_verified':rag,'web_citation_verified':web,'events':sorted(set(seen)),'transcript':event['transcript'],'answer_chars':len(event['answer']),
                              'checks':['device auth','shared history','web continues device conversation','web nonstream/stream lease','Chinese ASR','answer streaming','duplicate request','default silence','asynchronous on-demand WAV','HTTP Range','signed URL','empty audio','oversize audio','recording disconnect']},ensure_ascii=True))
        finally:
            if document_id:
                removed=await client.delete(f'http://127.0.0.1:8002/api/knowledge/documents/{document_id}',headers=web_headers)
                removed.raise_for_status()
            if cid:
                async with AsyncSessionLocal() as db:
                    state=await db.get(TerminalState,config['user_id'])
                    if state and state.conversation_id==cid:state.conversation_id=original
                    ids=(await db.scalars(__import__('sqlalchemy').select(VoiceTurn.request_id).where(VoiceTurn.conversation_id==cid))).all()
                    await db.execute(delete(VoiceTurn).where(VoiceTurn.conversation_id==cid))
                    await db.execute(delete(Message).where(Message.conversation_id==cid))
                    await db.execute(delete(Conversation).where(Conversation.id==cid))
                    await db.commit()
                for rid in ids:(ROOT/f'{rid}.wav').unlink(missing_ok=True)
            await async_engine.dispose()

if __name__=='__main__':asyncio.run(main())
