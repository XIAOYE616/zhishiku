"""验证启动时的增量表结构升级:能加列、能回填、重复执行不报错。

用 SQLite 模拟"升级前的老库"(只有旧字段),再跑一次 main 里的迁移函数。
运行:.\.venv311\Scripts\python.exe -m unittest tests.test_schema_migration -q
"""
import unittest

from sqlalchemy import inspect, text
from sqlalchemy.ext.asyncio import create_async_engine
from sqlalchemy.pool import StaticPool

from main import _upgrade_knowledge_schema

OLD_SCHEMA = [
    """
    CREATE TABLE knowledge_document (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        filename VARCHAR(255) NOT NULL,
        file_path VARCHAR(500) NOT NULL,
        file_type VARCHAR(20) NOT NULL,
        created_at DATETIME,
        content_hash VARCHAR(64)
    )
    """,
    """
    CREATE TABLE knowledge_chunk (
        id INTEGER PRIMARY KEY,
        document_id INTEGER NOT NULL,
        content TEXT NOT NULL,
        chunk_index INTEGER NOT NULL,
        created_at DATETIME
    )
    """,
    """
    CREATE TABLE knowledge_entity (
        id INTEGER PRIMARY KEY,
        user_id INTEGER NOT NULL,
        name VARCHAR(100) NOT NULL,
        entity_type VARCHAR(50) NOT NULL,
        description TEXT,
        created_at DATETIME
    )
    """,
]

SEED = [
    "INSERT INTO knowledge_document (id, user_id, filename, file_path, file_type) "
    "VALUES (1, 1, 'a.md', 'unused', 'txt')",
    "INSERT INTO knowledge_entity (id, user_id, name, entity_type) VALUES (1, 1, 'FastAPI', '技术')",
    "INSERT INTO knowledge_entity (id, user_id, name, entity_type) VALUES (2, 1, 'Starlette', '技术')",
    "INSERT INTO knowledge_chunk (id, document_id, content, chunk_index) VALUES (1, 1, '内容', 0)",
]


class SchemaMigrationTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine("sqlite+aiosqlite://", poolclass=StaticPool)
        async with self.engine.begin() as connection:
            for statement in OLD_SCHEMA:
                await connection.execute(text(statement))
            for statement in SEED:
                await connection.execute(text(statement))

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def _columns(self, table: str) -> set[str]:
        async with self.engine.connect() as connection:
            return await connection.run_sync(
                lambda sync: {column["name"] for column in inspect(sync).get_columns(table)}
            )

    async def test_upgrade_adds_columns_and_backfills(self):
        async with self.engine.begin() as connection:
            await connection.run_sync(_upgrade_knowledge_schema)

        self.assertTrue({"source_kind", "collection_id", "meta_json"} <= await self._columns("knowledge_document"))
        self.assertTrue(
            {"heading_path", "page_no", "token_count", "char_start", "char_end"}
            <= await self._columns("knowledge_chunk")
        )
        self.assertTrue({"normalized_name", "mention_count"} <= await self._columns("knowledge_entity"))

        async with self.engine.connect() as connection:
            rows = (
                await connection.execute(
                    text("SELECT id, normalized_name, mention_count FROM knowledge_entity ORDER BY id")
                )
            ).all()
        self.assertEqual([row[1] for row in rows], ["fastapi", "starlette"])
        self.assertEqual([row[2] for row in rows], [0, 0])

    async def test_upgrade_is_idempotent(self):
        async with self.engine.begin() as connection:
            await connection.run_sync(_upgrade_knowledge_schema)
        async with self.engine.begin() as connection:
            await connection.run_sync(_upgrade_knowledge_schema)   # 第二次不应报错

        columns = await self._columns("knowledge_chunk")
        self.assertIn("char_end", columns)

    async def test_existing_values_are_kept(self):
        async with self.engine.begin() as connection:
            await connection.run_sync(_upgrade_knowledge_schema)
            await connection.execute(
                text("UPDATE knowledge_document SET source_kind = 'chat' WHERE id = 1")
            )

        async with self.engine.connect() as connection:
            value = (
                await connection.execute(
                    text("SELECT source_kind FROM knowledge_document WHERE id = 1")
                )
            ).scalar()
        self.assertEqual(value, "chat")


if __name__ == "__main__":
    unittest.main()
