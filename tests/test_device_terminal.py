"""Protocol/ownership/failure tests in an isolated disposable MySQL database."""
import asyncio
import time
import unittest
from uuid import uuid4
from unittest.mock import AsyncMock, patch
from contextlib import ExitStack

from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from sqlalchemy.pool import NullPool
from config.database import async_engine, get_db
from models.user import Base, User
from models.chat import Conversation, Message
from models.device_terminal import TerminalState, VoiceTurn
from routers import device_terminal as terminal
from routers import xiaozhi
from routers.device import router as legacy
from services import device_bridge
from services.conversation_lock import conversation_lease


class TerminalTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.name='zhi_terminal_test_'+uuid4().hex[:12]
        cls.engine=create_async_engine(async_engine.url.set(database=cls.name),poolclass=NullPool,echo=False)
        cls.sessions=async_sessionmaker(cls.engine,expire_on_commit=False)
        async def setup():
            admin=create_async_engine(async_engine.url,poolclass=NullPool,echo=False)
            async with admin.begin() as c:await c.execute(text(f'CREATE DATABASE `{cls.name}` CHARACTER SET utf8mb4'))
            async with cls.engine.begin() as c:
                await c.run_sync(lambda sync: Base.metadata.create_all(sync,tables=[User.__table__,Conversation.__table__,Message.__table__,TerminalState.__table__,VoiceTurn.__table__]))
            await admin.dispose()
        asyncio.run(setup())

    @classmethod
    def tearDownClass(cls):
        assert cls.name.startswith('zhi_terminal_test_') and len(cls.name)==30
        async def cleanup():
            admin=create_async_engine(async_engine.url,poolclass=NullPool,echo=False)
            async with admin.begin() as c:await c.execute(text(f'DROP DATABASE `{cls.name}`'))
            await admin.dispose();await cls.engine.dispose()
        asyncio.run(cleanup())

    def setUp(self):
        async def seed():
            async with self.sessions() as db:
                for table in ('device_voice_turn','device_terminal','message','conversation','User'):
                    await db.execute(text('DELETE FROM '+table))
                db.add_all([User(userid=1,password='test'),User(userid=2,password='test')]);await db.commit()
                db.add(Conversation(id=2,user_id=2,title='other'));await db.commit()
        asyncio.run(seed())
        async def session():
            async with self.sessions() as db:yield db
        async def transcribe(pcm,**kwargs):return '我的知识库有哪些资料？'
        async def prepare(data,user,db):
            conversation=await db.get(Conversation,data.conversation_id)
            msg=Message(conversation_id=conversation.id,role='user',content=data.message);db.add(msg);await db.commit()
            return conversation,[],[],{},time.perf_counter()
        async def stream(*args,**kwargs):
            await asyncio.sleep(.15)
            yield '这是中文回答。'
            yield '内容已经保存。'
        self.stack=ExitStack()
        self.stack.enter_context(patch.object(terminal,'AsyncSessionLocal',self.sessions))
        self.stack.enter_context(patch.object(xiaozhi,'AsyncSessionLocal',self.sessions))
        self.stack.enter_context(patch.object(xiaozhi,'config',return_value={'user_id':1,'client_id':'test-device','token':'test-token','pairing_key':'pair-key','server_url':'http://127.0.0.1:8005'}))
        self.stack.enter_context(patch.object(device_bridge,'load_device_config',return_value={'token':'x'*40,'user_id':1}))
        self.stack.enter_context(patch.object(terminal.speech,'transcribe',transcribe))
        self.stack.enter_context(patch.object(terminal,'prepare_chat',prepare))
        self.stack.enter_context(patch.object(terminal,'stream_llm',stream))
        app=FastAPI();app.include_router(legacy);app.include_router(terminal.router);app.include_router(xiaozhi.router);app.dependency_overrides[get_db]=session
        self.client=self.stack.enter_context(TestClient(app))
        self.headers={'X-Device-Key':'x'*40}
        self.cid=self.client.post('/api/device/conversations',headers=self.headers,json={}).json()['id']

    def tearDown(self):
        from services import cache
        try:
            if cache._cache_client is not None:
                self.client.portal.call(cache._cache_client.aclose)
        finally:
            cache._cache_client=None
            self.stack.close()

    def start(self,rid=None):
        return {'type':'start','request_id':rid or str(uuid4()),'conversation_id':self.cid,'audio':{'rate':16000,'bits':16,'channels':1}}

    def record(self,ws,start):
        ws.send_json(start);self.assertEqual(ws.receive_json()['type'],'ready')
        ws.send_bytes(b'\1\0'*3200);ws.send_json({'type':'end','request_id':start['request_id']})

    def wait_done(self,ws):
        events=[]
        while True:
            event=ws.receive_json();events.append(event)
            if event['type']=='done':return event,events

    def test_auth_and_account_isolation(self):
        self.assertEqual(self.client.get('/api/device/terminal').status_code,401)
        for method,url in [('get','/api/device/conversations/2/messages'),('post','/api/device/conversations/2/select')]:
            self.assertEqual(getattr(self.client,method)(url,headers=self.headers).status_code,404)
        self.assertEqual(self.client.post('/api/device/conversations',headers=self.headers,json={'user_id':2}).status_code,422)

    def test_stream_history_and_duplicate(self):
        start=self.start()
        with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
            self.record(ws,start);done,events=self.wait_done(ws)
        self.assertEqual(done['status'],'completed');self.assertTrue(any(e['type']=='delta' for e in events))
        with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
            ws.send_json(start);self.assertEqual(ws.receive_json()['type'],'resume')
        rows=self.client.get(f'/api/device/conversations/{self.cid}/messages',headers=self.headers).json()['items']
        self.assertEqual([m['role'] for m in rows],['user','assistant'])

    def test_generation_survives_disconnect(self):
        start=self.start()
        with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
            self.record(ws,start);self.assertEqual(ws.receive_json()['type'],'state')
        for _ in range(60):
            state=self.client.get('/api/device/turns/'+start['request_id'],headers=self.headers).json()
            if state['status'] in terminal.FINAL:break
            time.sleep(.05)
        self.assertEqual(state['status'],'completed')

    def test_cancel_prevents_assistant_commit(self):
        async def slow(*args,**kwargs):
            await asyncio.sleep(10);yield '迟到的答案'
        with patch.object(terminal,'stream_llm',slow):
            start=self.start()
            with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
                self.record(ws,start);ws.receive_json()
                ws.send_json({'type':'cancel','request_id':start['request_id']})
                done,_=self.wait_done(ws)
            self.assertEqual(done['status'],'cancelled')
            rows=self.client.get(f'/api/device/conversations/{self.cid}/messages',headers=self.headers).json()['items']
            self.assertTrue(all(m['role']!='assistant' for m in rows))

    def test_model_failure_preserves_transcript(self):
        async def fail(*a,**k):raise RuntimeError('private provider detail');yield ''
        with patch.object(terminal,'stream_llm',fail):
            with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
                self.record(ws,self.start());done,_=self.wait_done(ws)
        self.assertEqual(done['status'],'failed');self.assertTrue(done['transcript']);self.assertNotIn('private',done['error'])

    def test_long_chinese_answer_is_complete(self):
        expected='长中文回答，需要完整保留。'*300
        async def long_stream(*a,**k):
            for offset in range(0,len(expected),57):yield expected[offset:offset+57]
        with patch.object(terminal,'stream_llm',long_stream):
            with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
                self.record(ws,self.start());done,events=self.wait_done(ws)
        self.assertEqual(done['answer'],expected)
        self.assertEqual(''.join(e['text'] for e in events if e['type']=='delta'),expected)

    def test_voice_search_mode_reaches_shared_chat(self):
        async def news(pcm):return '帮我查询今天的科技新闻'
        with patch.object(terminal.speech,'transcribe',news):
            for mode,expected in [('auto',True),('off',False),('on',True)]:
                observed=[]
                original=terminal.prepare_chat
                async def check(data,user,db):
                    observed.append(data.use_web)
                    return await original(data,user,db)
                with patch.object(terminal,'prepare_chat',check):
                    with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
                        start=self.start();start['search_mode']=mode
                        self.record(ws,start);done,events=self.wait_done(ws)
                self.assertEqual(observed,[expected]);self.assertEqual(done['status'],'completed')

    def test_source_markers_survive_model_omission(self):
        original=terminal.prepare_chat
        async def sourced(data,user,db):
            c,m,_,t,s=await original(data,user,db)
            return c,m,[{'source_type':'web','title':'测试资料','url':'https://example.com/source'}],t,s
        with patch.object(terminal,'prepare_chat',sourced):
            with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
                self.record(ws,self.start());done,_=self.wait_done(ws)
        self.assertIn('[1]',done['answer']);self.assertEqual(done['sources'][0]['source_type'],'web')

    def test_photo_answer_uses_shared_conversation_and_is_idempotent(self):
        rid=str(uuid4())
        jpeg=b'\xff\xd8photo-data\xff\xd9'
        with patch.object(terminal.bridge,'validate_jpeg'), patch.object(
            terminal.bridge,'describe_image',new_callable=AsyncMock,return_value='桌面上有一本项目手册'
        ) as vision:
            first=self.client.post(f'/api/device/capture-answer?request_id={rid}',headers={**self.headers,'Content-Type':'image/jpeg'},content=jpeg)
            second=self.client.post(f'/api/device/capture-answer?request_id={rid}',headers={**self.headers,'Content-Type':'image/jpeg'},content=jpeg)
        self.assertEqual(first.status_code,200)
        self.assertEqual(first.json()['status'],'completed')
        self.assertIn('项目手册',first.json()['transcript'])
        self.assertEqual(second.json(),first.json())
        vision.assert_awaited_once()
        rows=self.client.get(f'/api/device/conversations/{self.cid}/messages',headers=self.headers).json()['items']
        self.assertEqual([m['role'] for m in rows],['user','assistant'])
        self.assertIn('照片',rows[0]['content'])

    def test_xiaozhi_ota_requires_pairing_and_device_identity(self):
        path='/api/xiaozhi/ota/'
        self.assertEqual(self.client.post(path).status_code,401)
        headers={'Client-Id':'test-device'}
        self.assertEqual(self.client.post(path,headers=headers).status_code,401)
        reply=self.client.post(path+'?key=pair-key',headers=headers)
        self.assertEqual(reply.status_code,200)
        self.assertEqual(reply.json()['websocket']['version'],1)
        self.assertNotIn('firmware',reply.json())

    def test_xiaozhi_opus_turn_saves_shared_history_and_returns_audio(self):
        self._exercise_xiaozhi_opus_turn(False)

    def test_xiaozhi_single_turn_returns_scoped_answer_and_audio(self):
        self._exercise_xiaozhi_opus_turn(True)

    def test_native_vad_client_submits_from_server_fallback_without_stop_event(self):
        self._exercise_xiaozhi_opus_turn(True,device_vad=True)

    def _exercise_xiaozhi_opus_turn(self, single_turn, device_vad=False):
        import numpy as np
        import tempfile
        import wave
        from pathlib import Path
        from services.xiaozhi_audio import encode_pcm,OpusInput
        def synthesize(text,path):
            with wave.open(str(path),'wb') as wav:
                wav.setnchannels(1);wav.setsampwidth(2);wav.setframerate(16000)
                wav.writeframes(b'\0\0'*3200)
        headers={'Client-Id':'test-device','Authorization':'Bearer test-token'}
        pcm=(np.sin(np.arange(8000)*2*np.pi*440/16000)*4000).astype('<i2').tobytes()
        if device_vad:pcm+=bytes(32000*3)
        # A sine-tone fixture verifies protocol, not neural speech accuracy.
        from services.xiaozhi_audio import Utterance
        def protocol_detector(**kwargs):
            return Utterance(robust_vad=kwargs.get('robust_vad',False))
        with tempfile.TemporaryDirectory() as folder, patch.object(xiaozhi.speech,'ROOT',Path(folder)), patch.object(xiaozhi.speech,'synthesize',synthesize), patch.object(xiaozhi,'Utterance',side_effect=protocol_detector) as detector_class:
            detector_class.MAX_SECONDS=Utterance.MAX_SECONDS
            with self.client.websocket_connect('/api/xiaozhi/ws',headers=headers) as ws:
                ws.send_json({'type':'hello','version':1,'features':{'zhishiku_single_turn':single_turn,'zhishiku_device_vad':device_vad},'audio_params':{'format':'opus','sample_rate':16000,'channels':1,'frame_duration':60}})
                hello=ws.receive_json()
                self.assertEqual(hello['type'],'hello')
                ws.send_json({'type':'listen','state':'start','mode':'manual'})
                for packet in encode_pcm(pcm):ws.send_bytes(packet)
                if not device_vad:ws.send_json({'type':'listen','state':'stop'})
                if single_turn:
                    state=ws.receive_json()
                    self.assertEqual(state['state'],'thinking')
                    self.assertEqual(state['request_id'],hello['session_id'])
                    # Repeated submission is ignored while the first turn runs.
                    ws.send_json({'type':'listen','state':'stop'})
                recognized=ws.receive_json()
                self.assertEqual(recognized['type'],'stt')
                if single_turn:self.assertEqual(recognized['request_id'],hello['session_id'])
                self.assertEqual(ws.receive_json()['state'],'start')
                self.assertIn('中文回答',ws.receive_json()['text'])
                packets=[]
                while True:
                    event=ws.receive()
                    if event.get('bytes') is not None:packets.append(event['bytes'])
                    elif event.get('text'):
                        import json
                        if json.loads(event['text']).get('state')=='stop':break
                self.assertTrue(packets)
                decoder=OpusInput()
                self.assertTrue(b''.join(decoder.decode(packet) for packet in packets))
        rows=self.client.get(f'/api/device/conversations/{self.cid}/messages',headers=self.headers).json()['items']
        self.assertEqual([row['role'] for row in rows],['user','assistant'])

    def test_xiaozhi_single_turn_empty_audio_reports_scoped_error(self):
        headers={'Client-Id':'test-device','Authorization':'Bearer test-token'}
        with self.client.websocket_connect('/api/xiaozhi/ws',headers=headers) as ws:
            ws.send_json({'type':'hello','version':1,'features':{'zhishiku_single_turn':True},'audio_params':{'format':'opus','sample_rate':16000,'channels':1,'frame_duration':60}})
            hello=ws.receive_json()
            ws.send_json({'type':'listen','state':'start','mode':'manual'})
            ws.send_json({'type':'listen','state':'stop'})
            event=ws.receive_json()
            self.assertEqual(event['type'],'zhishiku_state')
            self.assertEqual(event['state'],'error')
            self.assertEqual(event['request_id'],hello['session_id'])

    def test_empty_oversize_wrong_format(self):
        for mode in ('empty','oversize','format'):
            with self.client.websocket_connect('/api/device/voice',headers=self.headers) as ws:
                start=self.start()
                if mode=='format':start['audio']['rate']=48000
                ws.send_json(start);event=ws.receive_json()
                if mode=='format':self.assertEqual(event['type'],'error');continue
                self.assertEqual(event['type'],'ready')
                if mode=='oversize':ws.send_bytes(b'\0'*16385)
                else:ws.send_json({'type':'end','request_id':start['request_id']})
                self.assertEqual(ws.receive_json()['type'],'error')

    def test_cross_worker_conversation_lease(self):
        # TestClient owns its own loop; do not reuse its cached connection on this thread.
        from redis.asyncio import Redis
        async def fresh():
            redis=Redis.from_url('redis://127.0.0.1:6379/2',decode_responses=True)
            lease_user=100000+int(time.time())
            try:
                with patch('services.conversation_lock.get_cache_client',return_value=redis):
                    async with conversation_lease(lease_user,self.cid):
                        with self.assertRaises(Exception) as caught:
                            async with conversation_lease(lease_user,self.cid):pass
                        self.assertEqual(caught.exception.status_code,409)
            finally:await redis.aclose()
        asyncio.run(fresh())


if __name__=='__main__':unittest.main()
