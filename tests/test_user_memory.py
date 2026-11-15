"""长期记忆的单元测试(纯逻辑 + SQLite,不依赖 MySQL)。

运行:.\.venv311\Scripts\python.exe -m unittest tests.test_user_memory -q
"""
import unittest

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from models.user import Base, User
from models.user_memory import UserMemory
from services import user_memory

TABLES = [User.__table__, UserMemory.__table__]


class CommandParseTests(unittest.TestCase):
    def test_extracts_content(self):
        cases = {
            "记住:我习惯用 VS Code": "我习惯用 VS Code",
            "帮我记住 D 盘是项目盘": "D 盘是项目盘",
            "记一下：周末要交实验报告": "周末要交实验报告",
        }
        for message, expected in cases.items():
            self.assertEqual(user_memory.extract_memory_command(message), expected)

    def test_rejects_questions_and_noise(self):
        for message in ("记住了吗", "记住这个", "你好", "", "记住"): 
            self.assertIsNone(user_memory.extract_memory_command(message))


class MemoryStoreTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with self.engine.begin() as connection:
            await connection.run_sync(
                lambda sync: Base.metadata.create_all(sync, tables=TABLES)
            )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.original_max = user_memory.MEMORY_MAX_ITEMS

    async def asyncTearDown(self):
        user_memory.MEMORY_MAX_ITEMS = self.original_max
        await self.engine.dispose()

    async def test_remember_dedupes_same_content(self):
        async with self.sessions() as db:
            db.add(User(userid=1, password="x"))
            await db.commit()
            first, created_first = await user_memory.remember(db, 1, "我习惯用 VS Code")
            second, created_second = await user_memory.remember(db, 1, "  我习惯用   VS Code ")
            await db.commit()
            items = await user_memory.list_memories(db, 1)

        self.assertTrue(created_first)
        self.assertFalse(created_second)
        self.assertEqual(first.id, second.id)
        self.assertEqual(len(items), 1)

    async def test_cap_keeps_newest(self):
        user_memory.MEMORY_MAX_ITEMS = 3
        async with self.sessions() as db:
            db.add(User(userid=1, password="x"))
            await db.commit()
            for index in range(5):
                await user_memory.remember(db, 1, f"第 {index} 条记忆")
            await db.commit()
            items = await user_memory.list_memories(db, 1)

        self.assertEqual(len(items), 3)
        self.assertEqual([item["content"] for item in items], ["第 4 条记忆", "第 3 条记忆", "第 2 条记忆"])

    async def test_context_respects_char_budget(self):
        async with self.sessions() as db:
            db.add(User(userid=1, password="x"))
            await db.commit()
            await user_memory.remember(db, 1, "短句")
            await user_memory.remember(db, 1, "长" * 400)
            context = await user_memory.build_memory_context(db, 1)

        self.assertTrue(context)
        self.assertLessEqual(len(context), user_memory.MEMORY_CONTEXT_CHARS + 8)
        self.assertIn("短句", context)

    async def test_delete_is_user_scoped(self):
        async with self.sessions() as db:
            db.add_all([User(userid=1, password="x"), User(userid=2, password="x")])
            await db.commit()
            memory, _ = await user_memory.remember(db, 1, "只属于一号用户")
            await db.commit()

            self.assertFalse(await user_memory.delete_memory(db, 2, memory.id))
            self.assertTrue(await user_memory.delete_memory(db, 1, memory.id))
            await db.commit()
            self.assertEqual(await user_memory.list_memories(db, 1), [])

    async def test_message_hook_saves_and_returns_content(self):
        async with self.sessions() as db:
            db.add(User(userid=1, password="x"))
            await db.commit()
            saved = await user_memory.maybe_remember_from_message(db, 1, "记住:文档都放 D 盘")
            await db.commit()
            items = await user_memory.list_memories(db, 1)

        self.assertEqual(saved, "文档都放 D 盘")
        self.assertEqual(len(items), 1)
        self.assertEqual(items[0]["source"], "chat")


if __name__ == "__main__":
    unittest.main()
