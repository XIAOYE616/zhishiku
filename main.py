from pathlib import Path
import asyncio
from contextlib import suppress

from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from fastapi.staticfiles import StaticFiles

from config.database import async_engine
from models.user import Base
from routers import chat, conversation, image, knowledge, message, user
from routers import knowledge_graph as knowledge_graph_api
from routers import knowledge_library as knowledge_library_api
from routers import memory as memory_api
from models.user_memory import UserMemory  # noqa: F401  (建表用)
from services.chat_migration import migrate_chat
from routers.speech import router as speech_router
from models.user import User  # noqa: F401  (Base 的表注册入口)
from models import conversation_summary  # noqa: F401
from models.knowledge import DocumentTag, KnowledgeCollection  # noqa: F401
from models.knowledge_graph import (  # noqa: F401
    KnowledgeEntity,
    KnowledgeEntityAlias,
    KnowledgeEntityDocument,
    KnowledgeRelation,
)
from models.knowledge_task import KnowledgeTask
from models.pdf_conversion_task import PdfConversionTask
from models.phone_task import PhoneTask
from starlette.concurrency import run_in_threadpool

from services.embedding import get_embedding_model
from services.reranker import get_reranker
from routers import notes
from routers import plans
from routers import phone
from services import phone_link
from services.note_migration import migrate_notes
from services.note_index import reconciliation_loop
from services.memory_migration import migrate_memory
from services.memory_index import reconciliation_loop as memory_reconciliation_loop
from services.upgrade_migration import migrate_upgrade
from services.task_runtime import reconciliation_loop as document_reconciliation_loop
from routers.document_jobs import router as document_jobs_router
from routers.index_tasks import router as index_tasks_router

app = FastAPI(title="智识库 API", redoc_url=None, swagger_ui_oauth2_redirect_url=None)
from services.api_errors import install_error_handlers
install_error_handlers(app)

app.add_middleware(
    CORSMiddleware,
    allow_origins=[
        "http://127.0.0.1:5173",
        "http://localhost:5173",
        "http://127.0.0.1:5174",
        "http://localhost:5174",
        "null",
    ],
    allow_credentials=False,
    allow_methods=["*"],
    allow_headers=["*"],
    expose_headers=["X-Knowledge-Sources", "X-Memory-Status"],
)


async def create_tables() -> None:
    async with async_engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
        await conn.run_sync(migrate_chat)
        await conn.run_sync(_upgrade_pdf_conversion_task_schema)
        await conn.run_sync(_upgrade_knowledge_schema)
        await conn.run_sync(migrate_notes)
        await conn.run_sync(migrate_memory)
        await conn.run_sync(migrate_upgrade)


def _upgrade_pdf_conversion_task_schema(connection) -> None:
    """Apply the additive schema update for installations created before V2."""
    from sqlalchemy import inspect, text

    inspector = inspect(connection)
    if "pdf_conversion_task" not in inspector.get_table_names():
        return
    existing = {column["name"] for column in inspector.get_columns("pdf_conversion_task")}
    additions = {
        "input_type": "VARCHAR(20) NULL",
        "conversion_mode": "VARCHAR(50) NULL",
        "quality_level": "VARCHAR(30) NULL",
        "quality_notes": "TEXT NULL",
        "page_count": "INT NULL",
        "duration_ms": "INT NULL",
        "used_device": "VARCHAR(60) NULL",
    }
    for name, definition in additions.items():
        if name not in existing:
            connection.execute(
                text(f"ALTER TABLE pdf_conversion_task ADD COLUMN {name} {definition}")
            )


def _upgrade_knowledge_schema(connection) -> None:
    """Additive upgrade for chunk metadata, graph entities and collections.

    全部是"加列/加索引",不删不改;老库升级后旧代码仍然可用。
    """
    from sqlalchemy import inspect, text

    inspector = inspect(connection)
    tables = set(inspector.get_table_names())

    def add(table: str, name: str, ddl: str) -> None:
        if table not in tables:
            return
        existing = {column["name"] for column in inspector.get_columns(table)}
        if name in existing:
            return
        connection.execute(text(f"ALTER TABLE `{table}` ADD COLUMN `{name}` {ddl}"))
        inspector.clear_cache()
        print(f"[schema] {table}.{name} added")

    add("knowledge_document", "source_kind", "VARCHAR(20) NOT NULL DEFAULT 'file'")
    add("knowledge_document", "collection_id", "INT NULL")
    add("knowledge_document", "meta_json", "TEXT NULL")

    add("knowledge_chunk", "heading_path", "VARCHAR(255) NULL")
    add("knowledge_chunk", "page_no", "INT NULL")
    add("knowledge_chunk", "token_count", "INT NULL")
    add("knowledge_chunk", "char_start", "INT NULL")
    add("knowledge_chunk", "char_end", "INT NULL")

    add("knowledge_entity", "normalized_name", "VARCHAR(100) NULL")
    add("knowledge_entity", "mention_count", "INT NOT NULL DEFAULT 0")

    if "knowledge_entity" in tables:
        connection.execute(
            text(
                "UPDATE knowledge_entity SET normalized_name = LOWER(TRIM(name)) "
                "WHERE normalized_name IS NULL"
            )
        )

    for table, name, columns in (
        ("knowledge_chunk", "ix_knowledge_chunk_doc_index", "`document_id`, `chunk_index`"),
        ("knowledge_entity", "ix_knowledge_entity_user_norm", "`user_id`, `normalized_name`"),
        ("knowledge_entity_document", "ix_kg_entity_doc_document", "`document_id`, `entity_id`"),
    ):
        if table not in tables:
            continue
        try:
            existing = {index["name"] for index in inspector.get_indexes(table)}
            if name in existing:
                continue
            connection.execute(text(f"CREATE INDEX `{name}` ON `{table}` ({columns})"))
            inspector.clear_cache()
            print(f"[schema] index {name} ensured")
        except Exception as error:  # 索引只是加速,失败不能让启动失败
            print(f"[schema] index {name} skipped: {error}")


@app.on_event("startup")
async def startup_event() -> None:
    await create_tables()

    print("Loading embedding model...")
    await run_in_threadpool(get_embedding_model)

    print("Loading reranker model...")
    await run_in_threadpool(get_reranker)

    print("AI models are ready.")
    app.state.note_reconciler = asyncio.create_task(reconciliation_loop())
    app.state.memory_reconciler = asyncio.create_task(memory_reconciliation_loop())
    app.state.document_reconciler = asyncio.create_task(document_reconciliation_loop())
    try:
        await phone_link.link.start()
    except OSError as error:
        # A busy port must not stop the web app; ADB control still works.
        print(f"Phone link listener unavailable on port {phone_link.link.port}: {error}")


@app.on_event("shutdown")
async def stop_note_reconciler():
    from services.terminal_speech import close_speech_worker
    await phone_link.link.stop()
    await asyncio.to_thread(close_speech_worker)
    task = getattr(app.state, "note_reconciler", None)
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
    task = getattr(app.state, 'memory_reconciler', None)
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
    task = getattr(app.state, 'document_reconciler', None)
    if task:
        task.cancel()
        with suppress(asyncio.CancelledError): await task
    from services.cache import close_cache_client
    await close_cache_client()


app.include_router(user.router)
app.include_router(document_jobs_router)
app.include_router(index_tasks_router)
app.include_router(chat.router)
app.include_router(conversation.router)
app.include_router(message.router)
app.include_router(knowledge.router)
app.include_router(knowledge_graph_api.router)
app.include_router(knowledge_library_api.router)
app.include_router(memory_api.router)
app.include_router(image.router)
app.include_router(notes.router)
app.include_router(notes.search_router)
app.include_router(plans.router)
app.include_router(phone.router)
app.include_router(speech_router)

# The backend serves the frontend so browser calls to /api stay same-origin.
frontend_dir = Path(__file__).resolve().parent / "frontend"
app.mount("/", StaticFiles(directory=frontend_dir, html=True), name="frontend")


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8002)
