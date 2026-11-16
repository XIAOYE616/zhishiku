"""Revision-specific note indexing with a durable database outbox."""
import asyncio
import hashlib
import logging
from datetime import datetime, timedelta
from sqlalchemy import delete, select
from config.database import AsyncSessionLocal
from models.note import NotePage, NoteIndexState, NoteChunk
from services.note_content import text_blocks
from services.knowledge_revision import lock_owner,bump_revision

logger = logging.getLogger(__name__)


def note_collection():
    from services.vector_store import client
    return client.get_or_create_collection("note_chunks", metadata={"hnsw:space": "cosine"})


def make_chunks(page_id, revision, title, body):
    from services.chunking import chunk_blocks
    from services.document_structure import Block, PARAGRAPH
    chunks = []
    for block_id, text in text_blocks(body):
        for index, chunk in enumerate(chunk_blocks([Block(PARAGRAPH, text)], doc_title=title)):
            content = chunk.text
            key = hashlib.sha256(f"{page_id}:{revision}:{block_id}:{index}".encode()).hexdigest()
            chunks.append({"id": key, "page_id": page_id, "block_id": block_id,
                           "page_revision": revision, "chunk_index": len(chunks), "content": content,
                           "embedding_text": chunk.embed_text})
    return chunks


async def index_page(page_id, revision):
    async with AsyncSessionLocal() as db:
        page = await db.get(NotePage, page_id)
        if not page:return 'superseded'
        await lock_owner(db,page.user_id)
        page=await db.scalar(select(NotePage).where(NotePage.id==page_id).with_for_update().execution_options(populate_existing=True))
        state = await db.scalar(select(NoteIndexState).where(NoteIndexState.page_id==page_id).with_for_update().execution_options(populate_existing=True))
        if not page or page.archived_at or page.revision != revision or not state or state.requested_revision != revision:
            return "superseded"
        if state.status == "ready" and state.indexed_revision == revision:
            return "ready"
        state.status, state.updated_at = "processing", datetime.now()
        await bump_revision(db,page.user_id)
        await db.commit()
        user_id, title, body = page.user_id, page.title, page.body_json
    try:
        chunks = make_chunks(page_id, revision, title, body)
        if chunks:
            from services.embedding import embed_texts
            vectors = await asyncio.to_thread(embed_texts, [c["embedding_text"] for c in chunks])
            collection = await asyncio.to_thread(note_collection)
            # A rebuild of the same revision can produce fewer token-safe chunks.
            # Remove obsolete ids; publication stays gated by ready state and SQL ids.
            await asyncio.to_thread(collection.delete, where={"$and": [{"page_id": page_id}, {"page_revision": revision}]})
            for start in range(0, len(chunks), 64):
                batch = chunks[start:start + 64]
                await asyncio.to_thread(collection.upsert, ids=[c["id"] for c in batch], documents=[c["content"] for c in batch], embeddings=vectors[start:start + 64], metadatas=[{
                    "user_id": user_id, "page_id": page_id, "block_id": c["block_id"], "page_revision": revision,
                    "chunk_id": c["id"], "index_key": f"{page_id}:{revision}"
                } for c in batch])
        async with AsyncSessionLocal() as db:
            # Lock the page before publishing; concurrent saves must serialize here.
            await lock_owner(db,user_id)
            page = await db.scalar(select(NotePage).where(NotePage.id == page_id).with_for_update())
            state = await db.scalar(select(NoteIndexState).where(NoteIndexState.page_id == page_id).with_for_update())
            if not page or not state or page.archived_at or page.revision != revision or state.requested_revision != revision:
                return "superseded"
            await db.execute(delete(NoteChunk).where(NoteChunk.page_id == page_id, NoteChunk.page_revision == revision))
            db.add_all([NoteChunk(**{k:v for k,v in c.items() if k != 'embedding_text'}) for c in chunks])
            state.indexed_revision, state.status, state.error = revision, "ready", None
            state.updated_at = datetime.now()
            await bump_revision(db,user_id)
            await db.commit()
        # Historical snapshots remain in NoteRevision; old projections can be removed.
        async with AsyncSessionLocal() as db:
            await db.execute(delete(NoteChunk).where(NoteChunk.page_id == page_id, NoteChunk.page_revision < revision))
            await db.commit()
        try:
            collection = await asyncio.to_thread(note_collection)
            await asyncio.to_thread(collection.delete, where={"$and": [{"page_id": page_id}, {"page_revision": {"$lt": revision}}]})
        except Exception:
            # Publishing succeeded; obsolete vectors are filtered by revision.
            logger.warning("旧笔记向量清理失败 page=%s revision=%s", page_id, revision, exc_info=True)
        return "ready"
    except Exception:
        logger.exception("笔记索引失败 page=%s revision=%s", page_id, revision)
        async with AsyncSessionLocal() as db:
            state = await db.scalar(select(NoteIndexState).where(NoteIndexState.page_id == page_id).with_for_update())
            if state and state.requested_revision == revision and state.status != 'ready':
                state.status, state.error, state.updated_at = "failed", "索引处理失败，正文已保存；请重试或查看服务日志", datetime.now()
                await db.commit()
        return "failed"


async def dispatch_pending():
    """Replay persisted intent after a failed broker send or a worker restart."""
    from worker.tasks import process_note_task
    now = datetime.now()
    async with AsyncSessionLocal() as db:
        rows = (await db.execute(select(NoteIndexState, NotePage).join(NotePage, NotePage.id == NoteIndexState.page_id).where(
            NotePage.archived_at.is_(None), NoteIndexState.status != "ready", NoteIndexState.attempts < 5
        ).order_by(NoteIndexState.dispatched_at.asc()).limit(100).with_for_update(skip_locked=True))).all()
        jobs = []
        for state, page in rows:
            age = (now - (state.dispatched_at or datetime.min)).total_seconds()
            wait = 300 if state.status == "processing" else 60
            if age < wait:
                continue
            state.dispatched_at, state.attempts = now, state.attempts + 1
            jobs.append((page.id, state.requested_revision))
        await db.commit()
    for page_id, revision in jobs:
        try:
            await asyncio.to_thread(process_note_task.apply_async, args=[page_id, revision], retry=False)
        except Exception:
            # The outbox remains pending. A later scan retries without losing content.
            logger.warning("笔记索引队列暂不可用，将自动重试 page=%s", page_id)
            async with AsyncSessionLocal() as db:
                state = await db.scalar(select(NoteIndexState).where(NoteIndexState.page_id == page_id).with_for_update())
                if state and state.requested_revision == revision and state.status != "ready":
                    state.status = "failed"
                    state.error = "索引队列暂不可用，正在重试；多次失败后可手动重新建立索引"
                    await db.commit()


async def reconciliation_loop():
    while True:
        try:
            await dispatch_pending()
        except Exception:
            logger.exception("笔记待索引扫描失败")
        await asyncio.sleep(15)
