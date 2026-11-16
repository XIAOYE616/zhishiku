import unittest
from datetime import datetime, timedelta
from types import SimpleNamespace as Obj
from unittest.mock import AsyncMock, Mock, patch
import httpx
from fastapi import FastAPI, Depends, Header
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from models.user import Base, User
from models.user_memory import UserMemory, UserMemoryIndex
from services import user_memory, memory_index as index, chat_service as chat
from services.memory_migration import migrate_memory
from config.database import get_db
from dependencies.auth import get_current_user
from schemas.chat import Chat, RegenerateChat


class MemoryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine('sqlite+aiosqlite:///:memory:')
        async with self.engine.begin() as connection:
            await connection.run_sync(lambda sync: Base.metadata.create_all(sync, tables=[User.__table__, UserMemory.__table__, UserMemoryIndex.__table__]))
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([User(userid=1, password='test'), User(userid=2, password='test')])
            await db.commit()

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def record(self, content, user_id=1, status='queued'):
        async with self.sessions() as db:
            memory, _ = await user_memory.remember(db, user_id, content, protected=True)
            await db.flush()
            state = await db.get(UserMemoryIndex, memory.id)
            state.status = status
            await db.commit()
            return memory

    async def test_exact_original_whitespace_and_long_text_survive(self):
        original = '\n    def compute():\n        return 1500\n' + '# detail\n' * 100
        memory = await self.record(original)
        async with self.sessions() as db:
            self.assertEqual((await db.get(UserMemory, memory.id)).content, original)
        self.assertEqual(user_memory.extract_memory_command('记住:' + original), original)

    async def test_protected_records_are_not_trimmed_and_deduplicate(self):
        original = await self.record('项目预算1500元')
        with patch.object(user_memory, 'MEMORY_MAX_ITEMS', 2):
            async with self.sessions() as db:
                repeated, created = await user_memory.remember(db, 1, original.content, protected=True)
                self.assertFalse(created)
                self.assertEqual(repeated.id, original.id)
                for number in range(6):
                    await user_memory.remember(db, 1, f'普通记录{number}')
                await db.commit()
                rows = (await db.execute(select(UserMemory))).scalars().all()
                self.assertEqual(len(rows), 3)
                self.assertIn(original.id, [row.id for row in rows])

    async def test_worker_is_idempotent_and_checks_hash(self):
        memory = await self.record('完整商品配置')
        with patch.object(index, 'AsyncSessionLocal', self.sessions), patch.object(index, 'index_record', Mock(return_value='full')) as worker:
            self.assertEqual(await index.process_memory(memory.id, 'wrong-hash'), 'superseded')
            worker.assert_not_called()
            self.assertEqual(await index.process_memory(memory.id, memory.content_hash), 'ready')
            self.assertEqual(await index.process_memory(memory.id, memory.content_hash), 'ready')
        worker.assert_called_once_with(memory.id, 1, memory.content_hash, memory.content)

    async def test_worker_failure_preserves_original_and_visible_status(self):
        memory = await self.record('保留这条预算记录')
        with patch.object(index, 'AsyncSessionLocal', self.sessions), patch.object(index, 'index_record', Mock(side_effect=RuntimeError('model unavailable'))):
            self.assertEqual(await index.process_memory(memory.id, memory.content_hash), 'failed')
        async with self.sessions() as db:
            self.assertEqual((await db.get(UserMemory, memory.id)).content, memory.content)
            self.assertEqual((await db.get(UserMemoryIndex, memory.id)).status, 'failed')
            result = await index.recall_memories(db, 1, '预算')
        self.assertEqual(result.status, 'unavailable')
        self.assertIn(memory.content, result.context)

    async def test_broker_failure_is_durable_and_backed_off(self):
        from worker.tasks import process_memory_task
        memory = await self.record('队列故障也不丢失')
        with patch.object(index, 'AsyncSessionLocal', self.sessions), patch.object(process_memory_task, 'apply_async', Mock(side_effect=RuntimeError('broker down'))) as send:
            await index.dispatch_pending()
            await index.dispatch_pending()
        self.assertEqual(send.call_count, 1)
        self.assertEqual(send.call_args.kwargs['args'], [memory.id, memory.content_hash])
        async with self.sessions() as db:
            state = await db.get(UserMemoryIndex, memory.id)
            self.assertEqual(state.attempts, 1)
            self.assertEqual(state.status, 'failed')

    async def test_exhausted_queue_does_not_stay_processing_forever(self):
        memory = await self.record('超时任务记录')
        async with self.sessions() as db:
            state = await db.get(UserMemoryIndex, memory.id)
            state.status, state.attempts, state.dispatched_at = 'processing', 5, datetime.now() - timedelta(minutes=10)
            await db.commit()
        with patch.object(index, 'AsyncSessionLocal', self.sessions):
            await index.dispatch_pending()
        async with self.sessions() as db:
            self.assertEqual((await db.get(UserMemoryIndex, memory.id)).status, 'failed')

    async def test_vector_results_recheck_owner_and_hash(self):
        target = await self.record('历史里准确的接口地址', status='ready')
        for n in range(4):
            await self.record(f'近期记录{n}', status='ready')
        foreign = await self.record('另一账号绝密配置', user_id=2, status='ready')
        with patch.object(index, '_query', Mock(return_value=[(foreign.id, foreign.content_hash), (target.id, 'stale')])):
            async with self.sessions() as db:
                result = await index.recall_memories(db, 1, '接口地址')
        self.assertNotIn(foreign.content, result.context)
        self.assertNotIn(target.content, result.context)
        with patch.object(index, '_query', Mock(return_value=[(target.id, target.content_hash)])):
            async with self.sessions() as db:
                result = await index.recall_memories(db, 1, '接口地址')
        self.assertIn(target.content, result.context)

    async def test_deleted_vectors_cannot_reappear(self):
        deleted = await self.record('已经删除的秘密', status='ready')
        await self.record('仍然可用的记录', status='ready')
        async with self.sessions() as db:
            self.assertTrue(await user_memory.delete_memory(db, 1, deleted.id))
            await db.commit()
        with patch.object(index, '_query', Mock(return_value=[(deleted.id, deleted.content_hash)])):
            async with self.sessions() as db:
                result = await index.recall_memories(db, 1, '秘密')
        self.assertNotIn(deleted.content, result.context)

    async def test_direct_id_bypasses_embedding_and_is_owner_scoped(self):
        target = await self.record('接口配置必须精确')
        with patch.object(index, '_query', Mock()) as query:
            async with self.sessions() as db:
                result = await index.recall_memories(db, 1, f'读取记忆 #{target.id}')
                foreign = await index.recall_memories(db, 2, f'读取记忆 #{target.id}')
        query.assert_not_called()
        self.assertIn(target.content, result.context)
        self.assertEqual(foreign.context, '')

    async def test_query_error_uses_recent_complete_original(self):
        target = await self.record('模型不可用时保留完整配置', status='ready')
        with patch.object(index, '_query', Mock(side_effect=TimeoutError())):
            async with self.sessions() as db:
                result = await index.recall_memories(db, 1, '配置')
        self.assertEqual(result.status, 'unavailable')
        self.assertIn(target.content, result.context)

    async def test_long_record_is_never_silently_cut_for_context(self):
        target = await self.record('精确事实' * 3000)
        result = index.pack_memories([target], 'ready')
        self.assertEqual(result.status, 'partial')
        self.assertNotIn(target.content[:50], result.context)
        self.assertFalse(result.sources[0]['loaded'])
        async with self.sessions() as db:
            self.assertEqual((await db.get(UserMemory, target.id)).content, target.content)

    async def test_api_default_opt_out_backfill_read_and_delete_permissions(self):
        from routers import memory as routes
        app = FastAPI()
        app.include_router(routes.router)
        async def session():
            async with self.sessions() as db:
                yield db
        async def user(x_test_user: int = Header(default=1), db=Depends(get_db)):
            return await db.get(User, x_test_user)
        app.dependency_overrides[get_db], app.dependency_overrides[get_current_user] = session, user
        with patch.object(routes, 'remove_vector', Mock()):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app), base_url='http://test') as client:
                original = '\n  x = 1500\n' + '# preserve\n' * 60
                response = await client.post('/api/memory', json={'content': original})
                self.assertEqual(response.status_code, 200)
                mid = response.json()['id']
                async with self.sessions() as db:
                    self.assertIsNone(await db.get(UserMemoryIndex, mid))
                self.assertEqual((await client.post('/api/memory/enhancement')).status_code, 200)
                self.assertEqual((await client.post('/api/memory/enhancement')).status_code, 200)
                self.assertEqual((await client.get(f'/api/memory/{mid}')).json()['data']['content'], original)
                self.assertEqual((await client.get(f'/api/memory/{mid}?content_hash=stale')).status_code, 409)
                self.assertEqual((await client.get(f'/api/memory/{mid}', headers={'X-Test-User': '2'})).status_code, 404)
                self.assertEqual((await client.delete(f'/api/memory/{mid}', headers={'X-Test-User': '2'})).status_code, 404)
                self.assertEqual((await client.delete(f'/api/memory/{mid}')).status_code, 200)
                self.assertEqual((await client.get(f'/api/memory/{mid}')).status_code, 404)
                self.assertEqual((await client.post('/api/memory', json={'content': 'x' * 16001})).status_code, 422)


class ChatModeTests(unittest.IsolatedAsyncioTestCase):
    async def test_default_mode_never_queries_memory_vectors(self):
        for enhanced in [False, True]:
            context = [{'role': 'user', 'content': 'hello'}]
            with patch.object(chat, 'get_conversation_by_id', AsyncMock(return_value=Obj(id=1))), patch.object(chat, 'resolve_scope', AsyncMock()), patch.object(chat, 'require_local_llm', AsyncMock()), patch.object(chat, 'get_messages', AsyncMock(return_value=[Obj(id=1, role='user', content='hello', sources_json=[])])), patch.object(chat, 'create_message', AsyncMock()), patch.object(chat, 'maybe_remember_from_message', AsyncMock(return_value=None)) as remember, patch.object(chat, 'build_conversation_context', AsyncMock(return_value=context)), patch.object(chat, 'build_memory_context', AsyncMock(return_value='recent')) as recent, patch.object(chat, 'recall_memories', AsyncMock(return_value=index.MemoryRecall('完整的关键记录', [], 'ready'))) as recall:
                _, messages, _, timings, _ = await chat.prepare_chat(Chat(conversation_id=1, message='hello', knowledge_mode='off', memory_enhanced=enhanced), Obj(userid=1), Obj())
            if enhanced:
                recall.assert_awaited_once()
                recent.assert_not_awaited()
                self.assertEqual(chat.memory_status_header(timings), 'ready')
            else:
                recall.assert_not_awaited()
                recent.assert_awaited_once()
                self.assertEqual(chat.memory_status_header(timings), 'off')
            self.assertEqual(remember.call_args.kwargs['enhanced'], enhanced)

    async def test_regeneration_preserves_mode_and_old_clients_default_off(self):
        from routers import chat as route
        self.assertFalse(Chat(conversation_id=1, message='hi').memory_enhanced)
        with patch.object(route, 'chat_stream', AsyncMock(return_value='ok')) as stream:
            await route.regenerate_chat(RegenerateChat(conversation_id=1, memory_enhanced=True), Obj(userid=1), Obj())
        self.assertTrue(stream.call_args.args[0].memory_enhanced)


class MigrationTests(unittest.IsolatedAsyncioTestCase):
    async def test_migration_is_additive_and_repeatable_on_legacy_table(self):
        engine = create_async_engine('sqlite+aiosqlite:///:memory:')
        try:
            async with engine.begin() as connection:
                await connection.run_sync(lambda sync: User.__table__.create(sync))
                await connection.execute(text('CREATE TABLE user_memory (id INTEGER PRIMARY KEY, user_id INTEGER NOT NULL, content TEXT NOT NULL, content_hash VARCHAR(64), source VARCHAR(20), created_at DATETIME)'))
                await connection.execute(text("INSERT INTO user_memory VALUES (1,1,'legacy original','hash','manual',CURRENT_TIMESTAMP)"))
                await connection.run_sync(migrate_memory)
                await connection.run_sync(migrate_memory)
                row = (await connection.execute(text('SELECT content, protected FROM user_memory WHERE id=1'))).one()
                self.assertEqual(tuple(row), ('legacy original', 0))
        finally:
            await engine.dispose()
