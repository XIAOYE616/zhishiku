"""Regression coverage for backend audit; no paid model calls or real user writes."""
import asyncio
import io
import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import httpx
from fastapi import FastAPI, Depends, Header, UploadFile, HTTPException
from fastapi.testclient import TestClient
from jose import jwt
from pydantic import ValidationError
from sqlalchemy import select, text, func
from sqlalchemy.ext.asyncio import create_async_engine, async_sessionmaker

from config.database import async_engine, get_db
from dependencies.auth import get_current_user
from models.user import Base, User
from models.knowledge import KnowledgeDocument, KnowledgeChunk, DocumentTag
from models.knowledge_graph import KnowledgeEntity, KnowledgeEntityDocument, KnowledgeRelation
from models.knowledge_task import KnowledgeTask
from routers import knowledge, image, user as user_routes, chat
from schemas.user import UserRegister
from schemas.chat import Chat
from schemas.conversation import ConversationCreate
from schemas.image import ImageGenerateRequest
from services import cache, knowledge_processor, graph_extractor
from services.upload_validation import read_upload, upload_basename
from services.llm import LocalLLMUnavailableError
from services.api_errors import install_error_handlers
from utils import jwt as tokens


class Boundaries(unittest.IsolatedAsyncioTestCase):
    async def test_bounded_upload_closes_and_rejects_before_reading_tail(self):
        file = SimpleNamespace(read=AsyncMock(return_value=b"x" * 11), close=AsyncMock())
        with self.assertRaises(HTTPException) as error:
            await read_upload(file, 10)
        self.assertEqual(error.exception.status_code, 413)
        file.read.assert_awaited_once_with(11)
        file.close.assert_awaited_once()

    async def test_empty_upload_closed(self):
        file = UploadFile(file=io.BytesIO(), filename="a.txt")
        with self.assertRaises(HTTPException):
            await read_upload(file, 10)
        self.assertTrue(file.file.closed)

    def test_filename_normalization(self):
        self.assertEqual(upload_basename(r"C:\tmp\a.txt"), "a.txt")
        for name in ("", "..", "x\x00.txt", "x" * 256):
            with self.assertRaises(HTTPException):
                upload_basename(name)

    def test_password_bytes_and_account_range(self):
        UserRegister(userid=10086, password="密" * 24)
        for value in ({"userid": -1, "password": "a"}, {"userid": 2147483648, "password": "a"},
                      {"userid": 1, "password": "密" * 25}):
            with self.assertRaises(ValidationError):
                UserRegister(**value)

    def test_signed_invalid_jwt_subjects_fail_closed(self):
        for subject in (None, [], {}, True, "-1", "2147483648", "1.0"):
            token = jwt.encode({"sub": subject}, tokens.SECRET_KEY, algorithm=tokens.ALGORITHM)
            self.assertIsNone(tokens.decode_access_token(token))

    def test_empty_chat_and_prompts_rejected_regenerate_allowed(self):
        with self.assertRaises(ValidationError):
            Chat(conversation_id=1, message=" \n ")
        Chat(conversation_id=1, message="", regenerate=True)
        for cls, value in ((ConversationCreate, {"title": " "}), (ImageGenerateRequest, {"prompt": " "})):
            with self.assertRaises(ValidationError):
                cls(**value)

    def test_note_extreme_values_and_depth_are_validation_errors(self):
        from services.note_content import validate_body
        for value in (float("inf"), float("nan")):
            with self.assertRaises(HTTPException) as error:
                validate_body({"type": "doc", "content": [{"type": "heading", "attrs": {"level": value}}]})
            self.assertEqual(error.exception.status_code, 422)
        nested = {"type": "paragraph"}
        for _ in range(1100): nested = {"type": "blockquote", "content": [nested]}
        with self.assertRaises(HTTPException): validate_body({"type": "doc", "content": [nested]})

    async def test_malformed_cache_is_a_miss(self):
        for data in ("{}", "null", "123", '[{"chunk_id":1}]', "not-json"):
            with patch.object(cache, "get_cache_client", return_value=SimpleNamespace(get=AsyncMock(return_value=data))):
                self.assertIsNone(await cache.get_rag_cache(1, "question"))

    async def test_graph_model_wrong_json_shape_is_safe(self):
        for value in ([], None, {"entities": "oops", "relations": [1, {}, {"source": []}]}):
            response = SimpleNamespace(choices=[SimpleNamespace(message=SimpleNamespace(content=json.dumps(value)))])
            with patch.object(graph_extractor.client.chat.completions, "create", AsyncMock(return_value=response)):
                self.assertEqual(await graph_extractor.extract_graph_from_chunk("test"), {"entities": [], "relations": []})

    async def test_stream_failure_before_text_returns_http_error(self):
        async def broken(*args, **kwargs):
            raise LocalLLMUnavailableError("模型暂不可用")
            yield "never"
        with patch.object(chat, "prepare_chat", AsyncMock(return_value=(SimpleNamespace(id=1), [], [], {}, 0))), \
             patch.object(chat, "stream_llm", broken):
            with self.assertRaises(HTTPException) as error:
                await chat.chat_stream.__wrapped__(Chat(conversation_id=1, message="a"), SimpleNamespace(userid=1), None)
            self.assertEqual(error.exception.status_code, 503)

    async def test_cache_is_scoped_by_requested_result_limit(self):
        from services import hybrid_retriever as hybrid
        keys = []
        async def cached(user, question, key):
            keys.append(key)
            return []
        with patch.object(hybrid, "snapshot_revision",AsyncMock(return_value=0)),patch.object(hybrid, "get_rag_cache", cached), patch.object(hybrid, "filter_live_sources", AsyncMock(return_value=[])):
            await hybrid.hybrid_search(None, 1, "question", limit=1)
            await hybrid.hybrid_search(None, 1, "question", limit=5)
        self.assertNotEqual(keys[0], keys[1])

    async def test_finished_phone_sse_returns_and_unsubscribes(self):
        from contextlib import asynccontextmanager
        from datetime import datetime
        from routers import phone
        @asynccontextmanager
        async def session(): yield None
        task = SimpleNamespace(id="done", goal="test", status="completed", controller="adb",
            max_actions=1, steps=[], summary="done", error=None, created_at=datetime.now(), updated_at=datetime.now())
        with patch.object(phone, "AsyncSessionLocal", session), patch.object(phone.registry, "get", AsyncMock(return_value=task)):
            response = await phone.task_events("done", SimpleNamespace(userid=1))
            events = [event async for event in response.body_iterator]
        self.assertEqual(len(events), 1)
        self.assertNotIn("done", phone.registry._subscribers)

    def test_invalid_image_never_calls_provider(self):
        app = FastAPI(); app.include_router(image.router)
        app.dependency_overrides[get_current_user] = lambda: SimpleNamespace(userid=1)
        with TestClient(app) as client, patch.object(image, "generate_image", AsyncMock()) as generate:
            result = client.post("/api/images/edit", data={"prompt": "摄影"}, files={"images": ("fake.png", b"not image", "image/png")})
            self.assertEqual(result.status_code, 400)
            generate.assert_not_called()

    def test_unexpected_api_error_is_sanitized(self):
        app = FastAPI(); install_error_handlers(app)
        @app.get("/broken")
        async def broken():
            raise RuntimeError("private-provider-password")
        with TestClient(app, raise_server_exceptions=False) as client:
            result = client.get("/broken")
        self.assertEqual(result.status_code, 500)
        self.assertNotIn("private-provider-password", result.text)
        self.assertIn("request_id", result.json())

    def test_openapi_operation_ids_are_unique_for_web_and_hardware(self):
        from main import app
        from device_server import app as device_app
        for application in (app, device_app):
            operations = [operation["operationId"] for path in application.openapi()["paths"].values()
                          for method, operation in path.items() if method in {"get", "post", "put", "patch", "delete"}]
            self.assertEqual(len(operations), len(set(operations)))


class KnowledgeLifecycle(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.name = "zhi_audit_" + uuid4().hex[:12]
        self.admin = create_async_engine(async_engine.url, echo=False)
        async with self.admin.begin() as connection:
            await connection.execute(text(f"CREATE DATABASE `{self.name}` CHARACTER SET utf8mb4"))
        self.engine = create_async_engine(async_engine.url.set(database=self.name), echo=False)
        async with self.engine.begin() as connection:
            await connection.run_sync(Base.metadata.create_all)
        self.sessions = async_sessionmaker(self.engine, expire_on_commit=False)
        async with self.sessions() as db:
            db.add_all([User(userid=1, password="test"), User(userid=2, password="test")]); await db.commit()
        async def session():
            async with self.sessions() as db:
                yield db
        async def owner(x_test_user: int = Header(default=1), db=Depends(get_db)):
            return await db.get(User, x_test_user)
        app = FastAPI(); app.include_router(knowledge.router); app.include_router(user_routes.router)
        app.dependency_overrides[get_db] = session; app.dependency_overrides[get_current_user] = owner
        self.client = httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://audit.test")
        self.folder = tempfile.TemporaryDirectory()
        self.patches = [patch.object(knowledge, "UPLOAD_DIR", Path(self.folder.name)),
                        patch.object(knowledge, "invalidate_user_rag_cache", AsyncMock()),
                        patch.object(knowledge, "delete_document_vectors"),
                        patch.object(knowledge.process_knowledge_task, "apply_async", return_value=None)]
        self.mocks = [p.start() for p in self.patches]

    async def asyncTearDown(self):
        for p in reversed(self.patches): p.stop()
        await self.client.aclose(); self.folder.cleanup(); await self.engine.dispose()
        assert self.name.startswith("zhi_audit_") and len(self.name) == 22
        async with self.admin.begin() as connection:
            await connection.execute(text(f"DROP DATABASE `{self.name}`"))
        await self.admin.dispose()

    async def upload(self, content=b"initial text", filename="test.txt"):
        result = await self.client.post("/api/knowledge/upload", files={"file": (filename, content, "text/plain")})
        self.assertEqual(result.status_code, 200, result.text)
        return result.json()

    async def fail(self, task_id):
        async with self.sessions() as db:
            task = await db.get(KnowledgeTask, task_id); task.status = "failed"; await db.commit()

    async def test_queue_failure_retains_replayable_intent_and_duplicate_is_idempotent(self):
        self.mocks[-1].side_effect = RuntimeError("queue offline")
        data = await self.upload()
        self.assertEqual(data["status"], "created")
        async with self.sessions() as db:
            self.assertEqual((await db.get(KnowledgeTask, data["task_id"])).status, "queued")
        self.mocks[-1].side_effect = None
        retried = await self.upload()
        self.assertEqual(retried["document_id"], data["document_id"])
        self.assertEqual(retried["status"], "duplicate")
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(KnowledgeTask)),1)

    async def test_concurrent_duplicate_upload_only_one_document(self):
        a, b = await asyncio.gather(self.upload(), self.upload())
        self.assertEqual({a["status"], b["status"]}, {"created", "duplicate"})
        self.assertEqual(a["document_id"], b["document_id"])
        self.assertEqual(len(list(Path(self.folder.name).iterdir())), 1)

    async def test_delete_active_or_foreign_document_is_rejected(self):
        data = await self.upload()
        url = f"/api/knowledge/documents/{data['document_id']}"
        self.assertEqual((await self.client.delete(url)).status_code, 409)
        self.assertEqual((await self.client.delete(url, headers={"x-test-user": "2"})).status_code, 404)

    async def test_delete_tagged_graph_document_cleans_foreign_keys(self):
        data = await self.upload(); await self.fail(data["task_id"])
        async with self.sessions() as db:
            chunk = KnowledgeChunk(document_id=data["document_id"], content="text", chunk_index=0)
            entity = KnowledgeEntity(user_id=1, name="test", entity_type="other")
            db.add_all([chunk, entity]); await db.flush()
            db.add_all([DocumentTag(document_id=data["document_id"], tag="tag"),
                KnowledgeEntityDocument(user_id=1, entity_id=entity.id, document_id=data["document_id"], chunk_id=chunk.id),
                KnowledgeRelation(user_id=1, source_entity_id=entity.id, target_entity_id=entity.id,
                                  document_id=data["document_id"], chunk_id=chunk.id, relation_type="关联")]); await db.commit()
        result = await self.client.delete(f"/api/knowledge/documents/{data['document_id']}")
        self.assertEqual(result.status_code, 200, result.text)
        async with self.sessions() as db:
            for model in (KnowledgeDocument, KnowledgeChunk, DocumentTag, KnowledgeEntityDocument, KnowledgeRelation, KnowledgeTask):
                self.assertEqual(await db.scalar(select(func.count()).select_from(model)), 0)
        self.assertEqual(list(Path(self.folder.name).iterdir()), [])

    async def test_update_cleans_graph_projection_and_keeps_tags(self):
        data = await self.upload(); await self.fail(data["task_id"])
        async with self.sessions() as db:
            db.add(DocumentTag(document_id=data["document_id"], tag="keep")); await db.commit()
        updated = await self.upload(b"changed text")
        self.assertEqual(updated["status"], "updated")
        async with self.sessions() as db:
            self.assertEqual(await db.scalar(select(func.count()).select_from(DocumentTag)), 1)
        self.assertEqual(len(list(Path(self.folder.name).iterdir())), 1)

    async def test_completed_worker_redelivery_does_not_parse(self):
        data = await self.upload()
        async with self.sessions() as db:
            task = await db.get(KnowledgeTask, data["task_id"]); task.status = "completed"; await db.commit()
        with patch.object(knowledge_processor, "AsyncSessionLocal", self.sessions), \
             patch.object(knowledge_processor, "extract_document_blocks", AsyncMock()) as parse:
            await knowledge_processor.process_knowledge_document(data["task_id"])
            parse.assert_not_called()

    async def test_worker_failure_rolls_back_before_terminal_status(self):
        data = await self.upload()
        with patch.object(knowledge_processor, "AsyncSessionLocal", self.sessions), \
             patch.object(knowledge_processor, "delete_document_vectors"), \
             patch.object(knowledge_processor, "extract_document_blocks", AsyncMock(side_effect=RuntimeError("decode failure"))):
            await knowledge_processor.process_knowledge_document(data["task_id"])
        async with self.sessions() as db:
            task = await db.get(KnowledgeTask, data["task_id"])
            self.assertEqual(task.status, "failed")
            self.assertNotIn("decode failure", task.error_message)

    async def test_chat_import_duplicate_failed_task_can_retry(self):
        from services import knowledge_import
        text = "用户: 这份资料如何整理\n豆包: 使用标签和集合\n".encode()
        with patch.object(knowledge_import, "UPLOAD_DIR", Path(self.folder.name)), \
             patch.object(knowledge_import, "invalidate_user_rag_cache", AsyncMock()):
            async with self.sessions() as db:
                first = await knowledge_import.import_chat_documents(db, 1, text, "chat.txt")
            entry = first["documents"][0]
            await self.fail(entry["task_id"])
            async with self.sessions() as db:
                second = await knowledge_import.import_chat_documents(db, 1, text, "chat.txt")
        retried = second["documents"][0]
        self.assertEqual(retried["status"], "retrying")
        self.assertEqual(retried["document_id"], entry["document_id"])
        self.assertNotEqual(retried["task_id"], entry["task_id"])

    async def test_memory_concurrent_deduplication(self):
        from services import user_memory
        from models.user_memory import UserMemory
        async with self.engine.begin() as c:
            await c.run_sync(lambda conn: UserMemory.__table__.create(conn, checkfirst=True))
        async def remember():
            async with self.sessions() as db:
                row, created = await user_memory.remember(db, 1, "喜欢简洁的中文回答")
                await db.commit()
                return row.id, created
        a, b = await asyncio.gather(remember(), remember())
        self.assertEqual(a[0], b[0]); self.assertEqual({a[1], b[1]}, {True, False})

    async def test_collection_concurrent_duplicate_returns_domain_error(self):
        from crud import knowledge_library
        async def create():
            async with self.sessions() as db:
                try:
                    row = await knowledge_library.create_collection(db, 1, "课程资料")
                    await db.commit(); return row.id
                except ValueError:
                    await db.rollback(); return "duplicate"
        a, b = await asyncio.gather(create(), create())
        self.assertEqual(sum(v == "duplicate" for v in (a, b)), 1)

    async def test_concurrent_register_duplicate_is_not_500(self):
        body = {"userid": 888, "password": "test-password"}
        responses = await asyncio.gather(self.client.post("/api/user/register", json=body), self.client.post("/api/user/register", json=body))
        self.assertEqual(sorted(r.status_code for r in responses), [200, 400])
