import unittest
from datetime import datetime
from uuid import uuid4
import httpx
from fastapi import FastAPI,Depends,Header
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine,async_sessionmaker
from config.database import async_engine,get_db
from dependencies.auth import get_current_user
from models.user import Base,User
from models.chat import Conversation,Message
from models.conversation_summary import ConversationSummary
from models.device_terminal import TerminalState,VoiceTurn
from routers import conversation,message
from crud.message import create_message


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_rename_owner_order_summary_invalidation_and_delete(self):
        name='zhi_lifecycle_'+uuid4().hex[:12]
        admin=create_async_engine(async_engine.url,echo=False);engine=None
        try:
            async with admin.begin() as c:await c.execute(text(f'CREATE DATABASE `{name}` CHARACTER SET utf8mb4'))
            engine=create_async_engine(async_engine.url.set(database=name),echo=False)
            async with engine.begin() as c:await c.run_sync(lambda sync:Base.metadata.create_all(sync,tables=[User.__table__,Conversation.__table__,Message.__table__,ConversationSummary.__table__,TerminalState.__table__,VoiceTurn.__table__]))
            sessions=async_sessionmaker(engine,expire_on_commit=False)
            async with sessions() as db:
                db.add_all([User(userid=1,password='test'),User(userid=2,password='test')]);await db.commit()
                db.add(Conversation(id=1,user_id=1,title='初始会话'));await db.commit()
                first=await create_message(db,1,'user','记住我使用 Python');second=await create_message(db,1,'assistant','好的')
                first.created_at=second.created_at=datetime(2026,1,1)
                db.add(ConversationSummary(conversation_id=1,content='旧摘要',last_message_id=second.id));await db.commit()
                first_id=first.id
            async def session():
                async with sessions() as db:yield db
            async def current(x_test_user:int=Header(default=1),db=Depends(get_db)):return await db.get(User,x_test_user)
            app=FastAPI();app.include_router(conversation.router);app.include_router(message.router);app.dependency_overrides[get_db]=session;app.dependency_overrides[get_current_user]=current
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test') as client:
                response=await client.get('/api/conversations/1/messages');self.assertEqual(response.json()['data'][0]['id'],first_id)
                self.assertEqual((await client.patch('/api/conversations/1',json={'title':'越权改名'},headers={'X-Test-User':'2'})).status_code,404)
                self.assertEqual((await client.patch('/api/conversations/1',json={'title':'更清楚的会话名称'})).status_code,200)
                listing=(await client.get('/api/conversations')).json()['data'][0];self.assertEqual(listing['title'],'更清楚的会话名称');self.assertTrue(listing['updated_at'])
                self.assertEqual((await client.delete(f'/api/messages/{first_id}')).status_code,200)
                async with sessions() as db:self.assertIsNone(await db.get(ConversationSummary,1))
                async with sessions() as db:
                    db.add(ConversationSummary(conversation_id=1,content='重建的摘要',last_message_id=2));db.add(TerminalState(user_id=1,conversation_id=1));await db.commit()
                self.assertEqual((await client.delete('/api/conversations/1')).status_code,200)
                async with sessions() as db:
                    self.assertIsNone(await db.get(Conversation,1));self.assertIsNone((await db.get(TerminalState,1)).conversation_id)
        finally:
            from services import cache
            if cache._cache_client is not None:
                await cache._cache_client.aclose()
                cache._cache_client = None
            if engine:await engine.dispose()
            assert name.startswith('zhi_lifecycle_') and len(name)==26
            async with admin.begin() as c:await c.execute(text(f'DROP DATABASE IF EXISTS `{name}`'))
            await admin.dispose()


if __name__=='__main__':unittest.main()
