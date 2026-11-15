"""图谱读写的 SQL 回归(需要本机 MySQL,使用独立临时库)。

运行:.\.venv311\Scripts\python.exe -m unittest tests.test_knowledge_graph -q
"""
import unittest
from uuid import uuid4

from sqlalchemy import text
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine

from config.database import async_engine
from crud.knowledge_graph import (
    entity_detail,
    find_entities_by_names,
    load_graph,
    save_chunk_graph,
)
from models.knowledge import KnowledgeChunk, KnowledgeCollection, KnowledgeDocument
from models.knowledge_graph import (
    KnowledgeEntity,
    KnowledgeEntityAlias,
    KnowledgeEntityDocument,
    KnowledgeRelation,
)
from models.user import Base, User

TABLES = [
    User.__table__,
    KnowledgeCollection.__table__,
    KnowledgeDocument.__table__,
    KnowledgeChunk.__table__,
    KnowledgeEntity.__table__,
    KnowledgeRelation.__table__,
    KnowledgeEntityAlias.__table__,
    KnowledgeEntityDocument.__table__,
]


class GraphQueryTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.db_name = "zhi_graph_test_" + uuid4().hex[:10]
        self.admin = create_async_engine(async_engine.url, echo=False)
        async with self.admin.begin() as connection:
            await connection.execute(
                text(f"CREATE DATABASE `{self.db_name}` CHARACTER SET utf8mb4")
            )
        self.engine = create_async_engine(
            async_engine.url.set(database=self.db_name), echo=False
        )
        async with self.engine.begin() as connection:
            await connection.run_sync(
                lambda sync: Base.metadata.create_all(sync, tables=TABLES)
            )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()
        async with self.admin.begin() as connection:
            await connection.execute(text(f"DROP DATABASE IF EXISTS `{self.db_name}`"))
        await self.admin.dispose()

    async def _seed(self, db):
        db.add_all([User(userid=1, password="x"), User(userid=2, password="x")])
        await db.commit()
        db.add_all(
            [
                KnowledgeDocument(id=1, user_id=1, filename="a.md", file_path="unused", file_type="txt"),
                KnowledgeDocument(id=2, user_id=1, filename="b.md", file_path="unused", file_type="txt"),
            ]
        )
        await db.commit()
        db.add_all(
            [
                KnowledgeChunk(id=1, document_id=1, content="FastAPI 使用 Starlette", chunk_index=0),
                KnowledgeChunk(id=2, document_id=2, content="Starlette 处理路由", chunk_index=0),
            ]
        )
        await db.commit()
        db.add_all(
            [
                KnowledgeEntity(id=1, user_id=1, name="FastAPI", normalized_name="fastapi", entity_type="技术", mention_count=2),
                KnowledgeEntity(id=2, user_id=1, name="Starlette", normalized_name="starlette", entity_type="技术", mention_count=2),
                KnowledgeEntity(id=3, user_id=2, name="别人的实体", normalized_name="别人的实体", entity_type="其他"),
            ]
        )
        await db.commit()
        db.add_all(
            [
                KnowledgeRelation(user_id=1, source_entity_id=1, target_entity_id=2, relation_type="依赖", document_id=1, chunk_id=1),
                KnowledgeRelation(user_id=1, source_entity_id=1, target_entity_id=2, relation_type="依赖", document_id=2, chunk_id=2),
                KnowledgeRelation(user_id=2, source_entity_id=3, target_entity_id=3, relation_type="关联"),
            ]
        )
        db.add_all(
            [
                KnowledgeEntityDocument(user_id=1, entity_id=1, document_id=1, chunk_id=1),
                KnowledgeEntityDocument(user_id=1, entity_id=2, document_id=1, chunk_id=1),
                KnowledgeEntityDocument(user_id=1, entity_id=1, document_id=2, chunk_id=2),
                KnowledgeEntityDocument(user_id=1, entity_id=2, document_id=2, chunk_id=2),
            ]
        )
        await db.commit()

    async def test_load_graph_nodes_links_and_isolation(self):
        async with self.sessions() as db:
            await self._seed(db)
            graph = await load_graph(db, user_id=1)
        self.assertEqual({node["name"] for node in graph["nodes"]}, {"FastAPI", "Starlette"})
        self.assertEqual(len(graph["links"]), 1)
        self.assertEqual(graph["links"][0]["weight"], 2)
        self.assertEqual(len(graph["communities"]), 1)
        self.assertFalse(graph["meta"]["truncated"])

    async def test_document_filter(self):
        async with self.sessions() as db:
            await self._seed(db)
            graph = await load_graph(db, user_id=1, document_id=2)
        self.assertEqual({node["name"] for node in graph["nodes"]}, {"FastAPI", "Starlette"})
        self.assertEqual(len(graph["links"]), 1)
        self.assertEqual(graph["links"][0]["weight"], 1)   # 这篇里只出现一次

    async def test_entity_detail_has_sources(self):
        async with self.sessions() as db:
            await self._seed(db)
            detail = await entity_detail(db, 1, 1)
            other = await entity_detail(db, 1, 3)
        self.assertIsNotNone(detail)
        self.assertEqual(detail["name"], "FastAPI")
        filenames = {source["filename"] for source in detail["sources"]}
        self.assertIn("a.md", filenames)
        self.assertIsNone(other)

    async def test_find_entities_matches_case_and_alias(self):
        async with self.sessions() as db:
            await self._seed(db)
            db.add(KnowledgeEntityAlias(user_id=1, entity_id=1, alias="fast api"))
            await db.commit()
            by_case = await find_entities_by_names(db, 1, ["FASTAPI"])
            by_alias = await find_entities_by_names(db, 1, ["fast api"])
            by_partial = await find_entities_by_names(db, 1, ["Star"])
        self.assertEqual([entity.id for entity in by_case], [1])
        self.assertEqual([entity.id for entity in by_alias], [1])
        self.assertEqual([entity.id for entity in by_partial], [2])

    async def test_save_chunk_graph_deduplicates(self):
        async with self.sessions() as db:
            await self._seed(db)
            graph = {
                "entities": [
                    {"name": "FastAPI", "entity_type": "技术", "description": "Web 框架"},
                    {"name": "fastapi", "entity_type": "技术", "description": ""},
                    {"name": "JWT", "entity_type": "技术", "description": "令牌"},
                ],
                "relations": [
                    {"source": "FastAPI", "target": "JWT", "relation_type": "使用"},
                    {"source": "FastAPI", "target": "JWT", "relation_type": "使用"},
                    {"source": "不存在", "target": "JWT", "relation_type": "使用"},
                ],
            }
            first = await save_chunk_graph(db, 1, 1, 1, graph)
            second = await save_chunk_graph(db, 1, 1, 1, graph)
            await db.commit()
        self.assertEqual(first["relation_count"], 1)
        self.assertEqual(second["relation_count"], 0)   # 同一条关系不会重复写入
        self.assertEqual(first["entity_count"], 2)      # FastAPI / fastapi 合并


if __name__ == "__main__":
    unittest.main()
