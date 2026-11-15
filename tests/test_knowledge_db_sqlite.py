"""用 SQLite 跑知识库的 SQL 逻辑,不依赖本机 MySQL。

覆盖:集合/标签读写、资料列表的元数据与过滤、图谱装载与按文档筛选、
实体去重与关系去重、关键词检索在非 MySQL 上自动回退 LIKE。

运行:.\.venv311\Scripts\python.exe -m unittest tests.test_knowledge_db_sqlite -q
"""
import unittest

from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool

from crud import knowledge_library as library
from crud.knowledge_graph import (
    entity_detail,
    find_entities_by_names,
    load_graph,
    save_chunk_graph,
)
from crud.knowledge_search import search_chunks_by_keyword
from models.knowledge import (
    DocumentTag,
    KnowledgeChunk,
    KnowledgeCollection,
    KnowledgeDocument,
)
from models.knowledge_graph import (
    KnowledgeEntity,
    KnowledgeEntityAlias,
    KnowledgeEntityDocument,
    KnowledgeRelation,
)
from models.knowledge_task import KnowledgeTask
from models.user import Base, User
from routers.knowledge import list_documents

TABLES = [
    User.__table__,
    KnowledgeCollection.__table__,
    KnowledgeDocument.__table__,
    KnowledgeChunk.__table__,
    KnowledgeTask.__table__,
    KnowledgeEntity.__table__,
    KnowledgeRelation.__table__,
    KnowledgeEntityAlias.__table__,
    KnowledgeEntityDocument.__table__,
    DocumentTag.__table__,
]


class KnowledgeSqlTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.engine = create_async_engine(
            "sqlite+aiosqlite://",
            poolclass=StaticPool,
        )
        async with self.engine.begin() as connection:
            await connection.run_sync(
                lambda sync: Base.metadata.create_all(sync, tables=TABLES)
            )
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)

    async def asyncTearDown(self):
        await self.engine.dispose()

    async def _seed(self, db):
        db.add_all([User(userid=1, password="x"), User(userid=2, password="x")])
        await db.commit()
        db.add_all(
            [
                KnowledgeDocument(id=1, user_id=1, filename="a.md", file_path="unused", file_type="txt"),
                KnowledgeDocument(id=2, user_id=1, filename="b.md", file_path="unused", file_type="txt", source_kind="chat"),
            ]
        )
        await db.commit()
        db.add_all(
            [
                KnowledgeChunk(id=1, document_id=1, content="FastAPI 使用 Starlette 处理路由", chunk_index=0,
                               heading_path="安装 › 依赖", token_count=12),
                KnowledgeChunk(id=2, document_id=2, content="豆包:检索为什么不准", chunk_index=0,
                               heading_path="对话", token_count=9),
            ]
        )
        await db.commit()

    async def test_collection_crud_and_assignment(self):
        async with self.sessions() as db:
            await self._seed(db)
            collection = await library.create_collection(db, 1, "课程资料")
            await db.commit()

            with self.assertRaises(ValueError):
                await library.create_collection(db, 1, "课程资料")

            await library.set_document_collection(db, 1, 1, collection.id)
            await db.commit()

            items = await library.list_collections(db, 1)
            self.assertEqual(items[0]["document_count"], 1)

            await library.rename_collection(db, 1, collection.id, "课程A")
            await db.commit()
            self.assertEqual((await library.list_collections(db, 1))[0]["name"], "课程A")

            await library.delete_collection(db, 1, collection.id)
            await db.commit()
            document = await db.get(KnowledgeDocument, 1)
            self.assertIsNone(document.collection_id)

    async def test_tags_replacement(self):
        async with self.sessions() as db:
            await self._seed(db)
            first = await library.set_document_tags(db, 1, 1, ["检索", "图谱", "检索"])
            await db.commit()
            self.assertEqual(first, ["检索", "图谱"])

            second = await library.set_document_tags(db, 1, 1, ["切分"])
            await db.commit()
            self.assertEqual(second, ["切分"])

            mapping = await library.tags_for_documents(db, [1, 2])
            self.assertEqual(mapping.get(1), ["切分"])
            self.assertNotIn(2, mapping)

    async def test_list_documents_metadata_and_filter(self):
        async with self.sessions() as db:
            await self._seed(db)
            collection = await library.create_collection(db, 1, "课程资料")
            await db.commit()
            await library.set_document_collection(db, 1, 2, collection.id)
            await library.set_document_tags(db, 1, 2, ["豆包"])
            await db.commit()

            user = await db.get(User, 1)
            everything = await list_documents(None, None, user, db)
            self.assertEqual(len(everything["data"]), 2)
            row = {item["id"]: item for item in everything["data"]}
            self.assertEqual(row[2]["source_kind"], "chat")
            self.assertEqual(row[2]["collection_id"], collection.id)
            self.assertEqual(row[2]["tags"], ["豆包"])

            filtered = await list_documents(collection.id, None, user, db)
            self.assertEqual([item["id"] for item in filtered["data"]], [2])

            by_tag = await list_documents(None, "豆包", user, db)
            self.assertEqual([item["id"] for item in by_tag["data"]], [2])

    async def test_graph_load_and_document_filter(self):
        async with self.sessions() as db:
            await self._seed(db)
            db.add_all(
                [
                    KnowledgeEntity(id=1, user_id=1, name="FastAPI", normalized_name="fastapi", entity_type="技术"),
                    KnowledgeEntity(id=2, user_id=1, name="Starlette", normalized_name="starlette", entity_type="技术"),
                ]
            )
            await db.commit()
            db.add_all(
                [
                    KnowledgeRelation(user_id=1, source_entity_id=1, target_entity_id=2,
                                      relation_type="依赖", document_id=1, chunk_id=1),
                    KnowledgeRelation(user_id=1, source_entity_id=1, target_entity_id=2,
                                      relation_type="依赖", document_id=2, chunk_id=2),
                    KnowledgeEntityDocument(user_id=1, entity_id=1, document_id=1, chunk_id=1),
                    KnowledgeEntityDocument(user_id=1, entity_id=2, document_id=1, chunk_id=1),
                ]
            )
            await db.commit()

            all_graph = await load_graph(db, user_id=1)
            self.assertEqual({node["name"] for node in all_graph["nodes"]}, {"FastAPI", "Starlette"})
            self.assertEqual(all_graph["links"][0]["weight"], 2)

            doc_graph = await load_graph(db, user_id=1, document_id=1)
            self.assertEqual(doc_graph["links"][0]["weight"], 1)

            detail = await entity_detail(db, 1, 1)
            self.assertEqual(detail["sources"][0]["filename"], "a.md")

    async def test_save_chunk_graph_merges_and_dedupes(self):
        async with self.sessions() as db:
            await self._seed(db)
            graph = {
                "entities": [
                    {"name": "FastAPI", "entity_type": "技术", "description": "Web 框架"},
                    {"name": "fastapi", "entity_type": "技术"},
                    {"name": "JWT", "entity_type": "技术"},
                ],
                "relations": [
                    {"source": "FastAPI", "target": "JWT", "relation_type": "使用"},
                    {"source": "fastapi", "target": "JWT", "relation_type": "使用"},
                    {"source": "不存在", "target": "JWT", "relation_type": "使用"},
                ],
            }
            first = await save_chunk_graph(db, 1, 1, 1, graph)
            second = await save_chunk_graph(db, 1, 1, 1, graph)
            await db.commit()

            self.assertEqual(first["entity_count"], 2)
            self.assertEqual(first["relation_count"], 1)
            self.assertEqual(second["relation_count"], 0)

            found = await find_entities_by_names(db, 1, ["FASTAPI"])
            self.assertEqual([entity.id for entity in found][:1], [1])

    async def test_keyword_search_falls_back_on_sqlite(self):
        async with self.sessions() as db:
            await self._seed(db)
            rows = await search_chunks_by_keyword(db, 1, "Starlette", 10)
            self.assertEqual(len(rows), 1)
            self.assertEqual(rows[0]["chunk_id"], 1)
            self.assertIn("heading_path", rows[0])


if __name__ == "__main__":
    unittest.main()
