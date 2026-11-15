"""Real retrieval/model regression with stale 'cannot browse' history, no device state changes."""
import asyncio
import json
import re
import sys
from pathlib import Path
from uuid import uuid4
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from sqlalchemy import delete
from config.database import AsyncSessionLocal,async_engine
from models.chat import Conversation,Message
from models.device_terminal import VoiceTurn
from routers.device_terminal import run_turn
from services.device_bridge import load_device_config

async def main():
    async_engine.echo=False
    uid=load_device_config()['user_id'];rid=str(uuid4());cid=None
    try:
        async with AsyncSessionLocal() as db:
            c=Conversation(user_id=uid,title='[临时验收] 联网新闻质量');db.add(c);await db.flush();cid=c.id
            db.add_all([Message(conversation_id=cid,role='user',content='今天有什么科技新闻？'),
                        Message(conversation_id=cid,role='assistant',content='我目前没有实时访问互联网的能力，无法查询新闻。')])
            db.add(VoiceTurn(request_id=rid,user_id=uid,conversation_id=cid,search_mode='auto'))
            await db.commit()
        async def transcript(pcm):return '查看今天的科技新闻。'
        with patch('routers.device_terminal.speech.transcribe',transcript):
            await run_turn(rid,b'')
        async with AsyncSessionLocal() as db:
            turn=await db.get(VoiceTurn,rid)
            assert turn.status=='completed',turn.error
            assert any(s.get('source_type')=='web' for s in turn.sources or [])
            assert not re.search(r'我.{0,12}(无法|不能|没有).{0,12}(联网|互联网|上网)|没有.{0,10}科技新闻',turn.answer),turn.answer
            print(json.dumps({'passed':True,'old_refusal_history_overridden':True,'web_sources':len(turn.sources or []),'answer':turn.answer},ensure_ascii=False))
    finally:
        if cid:
            async with AsyncSessionLocal() as db:
                await db.execute(delete(VoiceTurn).where(VoiceTurn.request_id==rid))
                await db.execute(delete(Message).where(Message.conversation_id==cid))
                await db.execute(delete(Conversation).where(Conversation.id==cid))
                await db.commit()
        await async_engine.dispose()

if __name__=='__main__':asyncio.run(main())
