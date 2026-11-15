"""Plans acceptance in an isolated disposable MySQL database."""
import asyncio
import unittest
from datetime import datetime
from uuid import uuid4
from unittest.mock import patch
import httpx
from fastapi import FastAPI, Depends, Header
from sqlalchemy import text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from config.database import async_engine, get_db
from dependencies.auth import get_current_user
from models.user import Base, User
from models.plan_task import PlanTask
from routers.plans import router
from routers.device import router as device_router
from services import plans, device_bridge


class PlansTests(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.database = 'zhi_plans_test_' + uuid4().hex[:12]
        cls.url = async_engine.url.set(database=cls.database)
        async def setup():
            admin = create_async_engine(async_engine.url, echo=False)
            async with admin.begin() as c:
                await c.execute(text(f'CREATE DATABASE `{cls.database}` CHARACTER SET utf8mb4'))
            await admin.dispose()
            engine = create_async_engine(cls.url, echo=False)
            async with engine.begin() as c:
                await c.run_sync(lambda sync: Base.metadata.create_all(sync, tables=[User.__table__, PlanTask.__table__]))
            await engine.dispose()
        asyncio.run(setup())

    @classmethod
    def tearDownClass(cls):
        assert cls.database.startswith('zhi_plans_test_') and len(cls.database) == 27
        async def cleanup():
            engine = create_async_engine(async_engine.url, echo=False)
            async with engine.begin() as c:
                await c.execute(text(f'DROP DATABASE `{cls.database}`'))
            await engine.dispose()
        asyncio.run(cleanup())

    async def asyncSetUp(self):
        self.engine = create_async_engine(self.url, echo=False)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            await db.execute(text('DELETE FROM plan_task'))
            await db.execute(text('DELETE FROM User'))
            db.add_all([User(userid=1,password='test'), User(userid=2,password='test')])
            await db.commit()
        app = FastAPI(); app.include_router(router); app.include_router(device_router)
        async def session():
            async with self.sessions() as db: yield db
        async def user(x_test_user: int = Header(default=1), db=Depends(get_db)):
            return await db.get(User,x_test_user)
        app.dependency_overrides[get_db] = session
        app.dependency_overrides[get_current_user] = user
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app),base_url='http://test')

    async def asyncTearDown(self):
        await self.client.aclose(); await self.engine.dispose()

    async def create(self, title='学习 FastAPI', day='2026-10-16'):
        r=await self.client.post('/api/plans',json={'title':title,'planned_date':day})
        self.assertEqual(r.status_code,201); return r.json()

    async def test_account_isolation_and_soft_delete(self):
        task=await self.create()
        other={'X-Test-User':'2'}
        self.assertEqual((await self.client.get('/api/plans?day=2026-10-16',headers=other)).json()['tasks'],[])
        self.assertEqual((await self.client.patch('/api/plans/'+task['id'],headers=other,json={'base_revision':1,'completed':True})).status_code,404)
        self.assertEqual((await self.client.request('DELETE','/api/plans/'+task['id'],json={'base_revision':1})).status_code,200)
        self.assertEqual((await self.client.get('/api/plans?day=2026-10-16')).json()['tasks'],[])

    async def test_completion_idempotence_and_conflict(self):
        task=await self.create();url='/api/plans/'+task['id']
        with patch.object(plans,'utc_now',return_value=datetime(2026,10,15,23,0)):
            first=(await self.client.patch(url,json={'base_revision':1,'completed':True})).json()
        with patch.object(plans,'utc_now',return_value=datetime(2026,10,16,2,0)):
            again=(await self.client.patch(url,json={'base_revision':2,'completed':True})).json()
        self.assertEqual(first['completed_at'],again['completed_at'])
        self.assertEqual((await self.client.patch(url,json={'base_revision':1,'completed':False})).status_code,409)
        undone=(await self.client.patch(url,json={'base_revision':3,'completed':False})).json()
        self.assertIsNone(undone['completed_at'])

    async def test_yesterday_uses_china_midnight_and_actual_completion(self):
        inside=await self.create('昨天实际完成','2026-10-01')
        boundary=await self.create('今天零点完成','2026-10-15')
        for task,stamp in [(inside,datetime(2026,10,15,15,59,59)),(boundary,datetime(2026,10,15,16,0))]:
            with patch.object(plans,'utc_now',return_value=stamp):
                await self.client.patch('/api/plans/'+task['id'],json={'base_revision':1,'completed':True})
        with patch.object(plans,'utc_now',return_value=datetime(2026,10,16,1)):
            r=(await self.client.get('/api/plans')).json()
        self.assertEqual(r['today'],'2026-10-16')
        self.assertEqual([t['id'] for t in r['yesterday_completed']],[inside['id']])

    async def test_invalid_inputs_and_edit_revision(self):
        self.assertEqual((await self.client.post('/api/plans',json={'title':'  ','planned_date':'2026-10-16'})).status_code,422)
        self.assertEqual((await self.client.post('/api/plans',json={'title':'x','planned_date':'2026-10-16','planned_time':'25:00'})).status_code,422)
        task=await self.create()
        self.assertEqual((await self.client.patch('/api/plans/'+task['id'],json={'base_revision':1,'title':None})).status_code,422)
        r=await self.client.patch('/api/plans/'+task['id'],json={'base_revision':1,'title':'修改标题','planned_time':'09:30'})
        self.assertEqual(r.json()['title'],'修改标题');self.assertEqual(r.json()['revision'],2)

    async def test_device_agenda_authentication_owner_and_size(self):
        await self.create()
        with patch.object(device_bridge,'load_device_config',side_effect=device_bridge.DeviceBridgeError('not configured')):
            self.assertEqual((await self.client.get('/api/device/agenda')).status_code,503)
        with patch.object(device_bridge,'load_device_config',return_value={'token':'x'*64,'user_id':1}):
            self.assertEqual((await self.client.get('/api/device/agenda')).status_code,401)
            r=await self.client.get('/api/device/agenda',headers={'X-Device-Key':'x'*64})
            self.assertEqual(r.status_code,200);self.assertIn('今日计划',r.text)
        item={'title':'😀'*160,'completed_at':'2026-10-15T10:00:00+08:00','planned_time':'23:59'}
        content=plans.device_text({'today':'2026-10-16','yesterday':'2026-10-15','tasks':[item]*12,'yesterday_completed':[item]*12})
        self.assertLess(len(content.encode('utf-8')),3072)
        self.assertIn('其余 4 项',content)

    async def test_device_checkbox_writes_and_rejects_stale_or_foreign_records(self):
        task=await self.create('设备完成测试')
        other=(await self.client.post('/api/plans',headers={'X-Test-User':'2'},json={'title':'另一个账号','planned_date':'2026-10-16'})).json()
        headers={'X-Device-Key':'x'*64}
        with patch.object(device_bridge,'load_device_config',return_value={'token':'x'*64,'user_id':1}):
            url='/api/device/agenda/'+task['id']
            self.assertEqual((await self.client.patch(url,json={'base_revision':1,'completed':True})).status_code,401)
            self.assertEqual((await self.client.patch(url,headers=headers,json={'base_revision':1,'completed':True,'user_id':2})).status_code,422)
            self.assertEqual((await self.client.patch('/api/device/agenda/'+other['id'],headers=headers,json={'base_revision':1,'completed':True})).status_code,404)
            r=await self.client.patch(url,headers=headers,json={'base_revision':1,'completed':True})
            self.assertEqual(r.status_code,200);self.assertIsNotNone(r.json()['completed_at'])
            self.assertEqual((await self.client.patch(url,headers=headers,json={'base_revision':1,'completed':False})).status_code,409)
            r=await self.client.patch(url,headers=headers,json={'base_revision':2,'completed':False})
            self.assertIsNone(r.json()['completed_at'])
            rows=(await self.client.get('/api/plans?day=2026-10-16')).json()['tasks']
            self.assertEqual(rows[0]['revision'],3);self.assertIsNone(rows[0]['completed_at'])
            items=(await self.client.get('/api/device/agenda/items',headers=headers)).json()
            self.assertNotIn(other['id'],str(items))
        import json
        sample={'id':'a'*36,'title':'😀'*160,'planned_time':'23:59','completed_at':'2026-10-15T12:00:00+08:00','revision':2147483647}
        compact=plans.device_items({'today':'2026-10-16','yesterday':'2026-10-15','tasks':[sample]*9,'yesterday_completed':[sample]*9})
        self.assertLess(len(json.dumps(compact,ensure_ascii=False,separators=(',',':')).encode()),6144)


if __name__=='__main__': unittest.main()
