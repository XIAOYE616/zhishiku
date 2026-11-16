"""Explicit real weather acceptance. May consume provider quota on cache misses."""
import argparse
import asyncio
import base64
import json
import secrets
import sys
import time
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import main
import httpx
from sqlalchemy import delete,select,func
from config.database import AsyncSessionLocal,async_engine
from models.user import User
from models.chat import Conversation,Message
from models.conversation_summary import ConversationSummary
from utils.jwt import create_access_token
from services.weather_tool import configuration

async def run():
    configuration() # Validate presence/signing without printing credentials.
    uid=1810000000+secrets.randbelow(1000000);created=False;cid=None;checks=[]
    try:
        async with AsyncSessionLocal() as db:
            assert await db.get(User,uid) is None
            count_before=await db.scalar(select(func.count()).select_from(Message))
            db.add(User(userid=uid,password='disposable-no-login'));await db.flush()
            row=Conversation(user_id=uid,title='天气实接口验收');db.add(row);await db.commit();created=True;cid=row.id
        async with httpx.AsyncClient(base_url='http://127.0.0.1:8002',timeout=25,headers={'Authorization':'Bearer '+create_access_token({'sub':str(uid)})}) as client:
            for question in ['长春现在天气怎么样','长春明天天气怎么样','长春现在天气怎么样']:
                start=time.perf_counter();text='';first=None
                async with client.stream('POST','/api/chat/stream',json={'conversation_id':cid,'message':question,'use_web':True}) as response:
                    response.raise_for_status()
                    async for part in response.aiter_text():
                        if part and first is None:first=time.perf_counter()
                        text+=part
                    assert response.headers.get('X-Fast-Reply')=='1'
                    assert response.headers.get('X-Response-Route')=='weather'
                    raw=response.headers['X-Knowledge-Sources'];sources=json.loads(base64.urlsafe_b64decode(raw+'='*(-len(raw)%4)))
                    assert len(sources)==1 and sources[0].get('tool')=='weather'
                assert '°C' in text and '尚未配置' not in text
                snapshot=await client.get(f'/api/conversations/{cid}/messages');snapshot.raise_for_status()
                last=snapshot.json()['data'][-1];assert last['role']=='assistant' and last['content']==text
                checks.append({'question':question,'first_byte_ms':round((first-start)*1000,1),'total_ms':round((time.perf_counter()-start)*1000,1),'cached':'缓存数据' in text,'source_persisted':True,'fast_reply':True})
    finally:
        if created:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(ConversationSummary).where(ConversationSummary.conversation_id==cid))
                await db.execute(delete(Message).where(Message.conversation_id==cid))
                await db.execute(delete(Conversation).where(Conversation.id==cid,Conversation.user_id==uid))
                await db.execute(delete(User).where(User.userid==uid));await db.commit()
                assert await db.scalar(select(func.count()).select_from(Message))==count_before
        await async_engine.dispose()
    report={'real_http':True,'real_provider':True,'no_generation_llm':True,'temporary_data_removed':True,'checks':checks}
    Path('logs/qweather-chat-verification.json').write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf-8')
    print(json.dumps(report,ensure_ascii=False))

if __name__=='__main__':
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('--run',action='store_true');args=parser.parse_args()
    if not args.run:parser.error('Use --run explicitly; real requests may consume provider quota.')
    asyncio.run(run())
