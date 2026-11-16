"""Integration tests use a uniquely named disposable MySQL database.

Run: .venv311/Scripts/python.exe -m pytest tests/test_notes.py -q
No production records or vector collections are modified.
"""
import asyncio
import copy
import unittest
from uuid import uuid4
from unittest.mock import AsyncMock, patch
import httpx
from fastapi import FastAPI, Depends, Header
from sqlalchemy import select, text
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker
from config.database import async_engine, get_db
from dependencies.auth import get_current_user
from models.user import Base, User
from models.chat import Conversation, Message
from models.note import NotePage, NoteRevision, NoteIndexState, NoteChunk
from models.knowledge import KnowledgeDocument, KnowledgeChunk
from routers import notes as routes
from schemas.note import RetrievalScope
from services.note_content import validate_body, text_blocks
from services.note_migration import migrate_notes
from services import note_index, note_search
REAL_DISPATCH = note_index.dispatch_pending


def body(text_value="中文笔记测试", bid=None):
    return {"type":"doc", "content":[{"type":"paragraph", "attrs":{"blockId":bid or str(uuid4())}, "content":[{"type":"text", "text":text_value}]}]}


class NotesIntegration(unittest.IsolatedAsyncioTestCase):
    @classmethod
    def setUpClass(cls):
        cls.database = "zhi_notes_test_" + uuid4().hex[:12]
        cls.url = async_engine.url.set(database=cls.database)
        async def initialize():
            admin = create_async_engine(async_engine.url, echo=False)
            async with admin.begin() as connection:
                await connection.execute(text(f"CREATE DATABASE `{cls.database}` CHARACTER SET utf8mb4"))
            await admin.dispose()
            engine = create_async_engine(cls.url, echo=False)
            async with engine.begin() as connection:
                await connection.run_sync(Base.metadata.create_all)
                await connection.run_sync(migrate_notes)
                await connection.run_sync(migrate_notes)
            await engine.dispose()
        asyncio.run(initialize())

    @classmethod
    def tearDownClass(cls):
        assert cls.database.startswith("zhi_notes_test_") and len(cls.database) == 27
        async def cleanup():
            engine = create_async_engine(async_engine.url, echo=False)
            async with engine.begin() as connection:
                await connection.execute(text(f"DROP DATABASE `{cls.database}`"))
            await engine.dispose()
        asyncio.run(cleanup())

    async def asyncSetUp(self):
        self.engine = create_async_engine(self.url, echo=False)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        self.owner = int(uuid4().hex[:6],16) + 100000
        self.other = self.owner + 20000000
        async with self.sessions() as db:
            db.add_all([User(userid=self.owner,password="test-only"),User(userid=self.other,password="test-only")]);await db.commit()
        self.app = FastAPI()
        self.app.include_router(routes.router);self.app.include_router(routes.search_router)
        async def session():
            async with self.sessions() as db:
                yield db
        async def user(x_test_user: int = Header(), db=Depends(get_db)):
            return await db.get(User,x_test_user)
        self.app.dependency_overrides[get_db] = session
        self.app.dependency_overrides[get_current_user] = user
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),base_url="http://notes.test",headers={"x-test-user":str(self.owner)})
        self.dispatch = patch("services.note_index.dispatch_pending", new=AsyncMock())
        self.dispatch.start()

    async def asyncTearDown(self):
        self.dispatch.stop();await self.client.aclose();await self.engine.dispose()

    async def create(self, title="测试页面", parent=None, content=None):
        r=await self.client.post("/api/pages",json={"title":title,"parent_id":parent,"body_json":content or body()})
        self.assertEqual(r.status_code,201,r.text)
        return r.json()["data"]

    async def test_save_conflict_and_revision_restore(self):
        page=await self.create()
        saved=await self.client.put(f"/api/pages/{page['id']}",json={"base_revision":1,"title":"新版","body_json":body("更新后内容")})
        self.assertEqual(saved.status_code,200,saved.text)
        conflict=await self.client.put(f"/api/pages/{page['id']}",json={"base_revision":1,"title":"覆盖尝试","body_json":body()})
        self.assertEqual(conflict.status_code,409)
        restored=await self.client.post(f"/api/pages/{page['id']}/restore",json={"base_revision":2,"revision":1})
        self.assertEqual(restored.status_code,200,restored.text)
        self.assertEqual(restored.json()["data"]["revision"],3)
        self.assertEqual(restored.json()["data"]["title"],"测试页面")

    async def test_concurrent_saves_only_one_wins(self):
        page=await self.create()
        async def save(title):
            return await self.client.put(f"/api/pages/{page['id']}",json={"base_revision":1,"title":title,"body_json":body(title)})
        results=await asyncio.gather(save("窗口一"),save("窗口二"))
        self.assertEqual(sorted(r.status_code for r in results),[200,409])

    async def test_cross_user_access_search_move_revision(self):
        page=await self.create("私人资料唯一标题")
        headers={"x-test-user":str(self.other)}
        for suffix in ("","/revisions","/revisions/1"):
            self.assertEqual((await self.client.get(f"/api/pages/{page['id']}{suffix}",headers=headers)).status_code,404)
        self.assertEqual((await self.client.post(f"/api/pages/{page['id']}/move",headers=headers,json={})).status_code,404)
        search=(await self.client.get("/api/workspace/search?q=私人资料唯一标题",headers=headers)).json()
        self.assertEqual(search["data"],[])
        own=await self.create()
        self.assertEqual((await self.client.post("/api/pages",headers=headers,json={"parent_id":own["id"]})).status_code,404)

    async def test_tree_move_cycle_and_favorite(self):
        parent=await self.create();child=await self.create(parent=parent["id"])
        r=await self.client.post(f"/api/pages/{parent['id']}/move",json={"parent_id":child["id"]})
        self.assertEqual(r.status_code,422)
        self.assertEqual((await self.client.patch(f"/api/pages/{child['id']}",json={"is_favorite":True})).status_code,200)
        tree=(await self.client.get("/api/pages/tree")).json()["data"]
        self.assertTrue(next(p for p in tree if p["id"]==child["id"])["is_favorite"])

    async def test_concurrent_tree_moves_cannot_create_cycle(self):
        a=await self.create();b=await self.create()
        results=await asyncio.gather(self.client.post(f"/api/pages/{a['id']}/move",json={"parent_id":b["id"]}), self.client.post(f"/api/pages/{b['id']}/move",json={"parent_id":a["id"]}))
        self.assertEqual(sorted(r.status_code for r in results),[200,422])

    async def test_archive_restores_only_its_own_subtree(self):
        parent=await self.create();child=await self.create(parent=parent["id"]);already=await self.create(parent=child["id"])
        await self.client.post(f"/api/pages/{already['id']}/archive")
        await self.client.post(f"/api/pages/{parent['id']}/archive")
        self.assertEqual((await self.client.get(f"/api/pages/{child['id']}")).status_code,404)
        await self.client.post(f"/api/pages/{parent['id']}/unarchive")
        self.assertEqual((await self.client.get(f"/api/pages/{child['id']}")).status_code,200)
        self.assertEqual((await self.client.get(f"/api/pages/{already['id']}")).status_code,404)
        self.assertEqual((await self.client.get(f"/api/pages/{already['id']}/revisions/1")).status_code,200)

    async def test_restore_with_archived_parent_moves_to_root(self):
        parent=await self.create();child=await self.create(parent=parent["id"])
        await self.client.post(f"/api/pages/{child['id']}/archive")
        await self.client.post(f"/api/pages/{parent['id']}/archive")
        restored=await self.client.post(f"/api/pages/{child['id']}/unarchive")
        self.assertIsNone(restored.json()["data"]["parent_id"])

    async def test_chinese_search_block_anchor_and_archived_filter(self):
        content=body("旅行规划去杭州西湖，预算两千元")
        page=await self.create("旅行计划",content=content)
        r=(await self.client.get("/api/workspace/search?q=杭州西湖")).json()["data"]
        self.assertEqual(r[0]["page_id"],page["id"])
        self.assertEqual(r[0]["block_id"],content["content"][0]["attrs"]["blockId"])
        await self.client.post(f"/api/pages/{page['id']}/archive")
        self.assertEqual((await self.client.get("/api/workspace/search?q=杭州西湖")).json()["data"],[])

    async def test_long_content_and_payload_limits(self):
        page=await self.create(content=body("中文"*40000))
        self.assertGreater(len(page["body_json"]["content"][0]["content"][0]["text"]),65535)
        response=await self.client.post("/api/pages",json={"body_json":body("文"*700000)})
        self.assertEqual(response.status_code,413)

    async def test_index_publishing_stale_guard_and_failure(self):
        page=await self.create()
        async with self.sessions() as db:
            state=await db.get(NoteIndexState,page["id"]);state.requested_revision=2
            p=await db.get(NotePage,page["id"]);p.revision=2
            await db.commit()
        with patch.object(note_index,"AsyncSessionLocal",self.sessions):
            self.assertEqual(await note_index.index_page(page["id"],1),"superseded")
            with patch("services.embedding.embed_texts",side_effect=RuntimeError("simulated model outage")):
                self.assertEqual(await note_index.index_page(page["id"],2),"failed")
        async with self.sessions() as db:
            p=await db.get(NotePage,page["id"]);state=await db.get(NoteIndexState,page["id"])
            self.assertTrue(p.body_json);self.assertEqual(state.status,"failed");self.assertIsNone(state.indexed_revision)

    async def test_new_save_while_embedding_does_not_publish_old_version(self):
        page=await self.create()
        class Collection:
            def upsert(self,**kwargs): pass
            def delete(self,**kwargs): pass
        async def slow_embed(*args,**kwargs):
            async with self.sessions() as db:
                p=await db.get(NotePage,page["id"]);state=await db.get(NoteIndexState,page["id"])
                p.revision=2;state.requested_revision=2;state.status="queued";await db.commit()
            return [[0.1]*4]
        original=asyncio.to_thread
        async def intercepted(func,*args,**kwargs):
            if getattr(func,"__name__",None)=="embed_texts":return await slow_embed()
            return await original(func,*args,**kwargs)
        with patch.object(note_index,"AsyncSessionLocal",self.sessions),patch.object(note_index,"note_collection",return_value=Collection()),patch.object(note_index.asyncio,"to_thread",side_effect=intercepted):
            self.assertEqual(await note_index.index_page(page["id"],1),"superseded")
        async with self.sessions() as db:
            state=await db.get(NoteIndexState,page["id"]);self.assertIsNone(state.indexed_revision)

    async def test_outbox_retries_failed_broker_and_keeps_saved_body(self):
        page=await self.create()
        # Stop the endpoint mock so the real outbox can be exercised.
        with patch.object(note_index,"AsyncSessionLocal",self.sessions),patch("worker.tasks.process_note_task.apply_async",side_effect=RuntimeError("broker offline")):
            await REAL_DISPATCH()
        async with self.sessions() as db:
            state=await db.get(NoteIndexState,page["id"]);self.assertEqual(state.attempts,1)
            self.assertEqual(state.status,"failed");self.assertTrue((await db.get(NotePage,page["id"])).body_json)

    async def test_ready_index_redelivery_does_not_repeat_embedding(self):
        page=await self.create()
        async with self.sessions() as db:
            state=await db.get(NoteIndexState,page["id"]);state.indexed_revision=1;state.status="ready";await db.commit()
        with patch.object(note_index,"AsyncSessionLocal",self.sessions),patch("services.embedding.embed_texts") as embed:
            self.assertEqual(await note_index.index_page(page["id"],1),"ready")
            embed.assert_not_called()

    async def test_cache_scope_version_and_live_reference_validation(self):
        page=await self.create();scope=RetrievalScope(type="page",page_id=page["id"])
        async with self.sessions() as db:
            state=await db.get(NoteIndexState,page["id"]);state.indexed_revision=1;state.status="ready";await db.commit()
            before=await note_search.scope_fingerprint(db,self.owner,scope)
            candidate={"source_type":"page","page_id":page["id"],"source_revision":1,"chunk_id":"note-test"}
            self.assertEqual(len(await note_search.filter_live_sources(db,self.owner,[candidate],scope)),1)
        await self.client.put(f"/api/pages/{page['id']}",json={"base_revision":1,"title":"新版","body_json":body("新版")})
        async with self.sessions() as db:
            after=await note_search.scope_fingerprint(db,self.owner,scope)
            self.assertNotEqual(before,after)
            self.assertEqual(await note_search.filter_live_sources(db,self.owner,[candidate],scope),[])

    async def test_message_sources_survive_history_reload(self):
        from crud.message import create_message
        from routers.conversation import get_conversation_messages
        async with self.sessions() as db:
            conv=Conversation(user_id=self.owner,title="test");db.add(conv);await db.commit()
            sources=[{"source_type":"page","page_id":"test-page","block_id":"test-block","source_revision":2,"excerpt":"引用摘录"}]
            await create_message(db,conv.id,"assistant","测试回答",sources=sources)
            data=await get_conversation_messages(conv.id,await db.get(User,self.owner),db)
            self.assertEqual(data["data"][0]["sources"],sources)


class ContentValidation(unittest.TestCase):
    def test_safe_content_ids_and_links(self):
        original=body();original["content"]*=2
        clean=validate_body(original)
        self.assertNotEqual(clean["content"][0]["attrs"]["blockId"],clean["content"][1]["attrs"]["blockId"])
        unsafe=body();unsafe["content"][0]["content"][0]["marks"]=[{"type":"link","attrs":{"href":"javascript:alert(1)"}}]
        self.assertNotIn("marks",validate_body(unsafe)["content"][0]["content"][0])

    def test_bad_schema_is_rejected(self):
        from fastapi import HTTPException
        for invalid in ({"type":"iframe"},{"type":"doc","content":[{"type":"text","text":"oops"}]},{"type":"doc","content":[{"type":"heading","attrs":{"level":"bad"}}]}):
            with self.assertRaises(HTTPException):validate_body(invalid)

    def test_file_page_rrf_identity_does_not_collide(self):
        from services.hybrid_retriever import merge_with_rrf
        result=merge_with_rrf([{"chunk_id":1,"content":"file"}],[{"chunk_id":1,"source_type":"page","content":"page"}])
        self.assertEqual(len(result),2)
