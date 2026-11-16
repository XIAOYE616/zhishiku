import asyncio
from sqlalchemy import select
from models.note import NotePage, NoteIndexState, NoteChunk
from services.notes import resolve_scope


async def eligible_pages(db, user_id, scope):
    pages = await resolve_scope(db, user_id, scope)
    if not pages:
        return []
    states = {s.page_id: s for s in (await db.scalars(select(NoteIndexState).where(NoteIndexState.page_id.in_([p.id for p in pages])))).all()}
    # Never use an older index for a newer page revision.
    return [p for p in pages if p.id in states and states[p.id].status == 'ready' and states[p.id].indexed_revision == p.revision]


def as_result(chunk, title):
    return {"source_type": "page", "page_id": chunk.page_id, "block_id": chunk.block_id,
            "source_revision": chunk.page_revision, "chunk_id": chunk.id,
            "filename": title, "content": chunk.content}


async def note_candidates(db, user_id, scope, question, keywords, limit):
    pages = await eligible_pages(db, user_id, scope)
    if not pages:
        return [], []
    valid = {p.id: p for p in pages}
    rows = (await db.scalars(select(NoteChunk).where(NoteChunk.page_id.in_(list(valid))))).all()
    rows = [r for r in rows if r.page_revision == valid[r.page_id].revision]
    needle = question.lower().strip()
    ranked = [(sum(word.lower() in c.content.lower() for word in keywords) + 3 * bool(needle and needle in c.content.lower()), c) for c in rows]
    ranked.sort(key=lambda pair: pair[0], reverse=True)
    keyword = [as_result(c, valid[c.page_id].title) for score, c in ranked if score > 0][:limit]
    vectors = []
    try:
        from services.embedding import embed_query
        from services.note_index import note_collection
        embedding = await asyncio.to_thread(embed_query, question)
        collection = await asyncio.to_thread(note_collection)
        keys = [f"{p.id}:{p.revision}" for p in pages]
        result = await asyncio.to_thread(collection.query, query_embeddings=[embedding], n_results=limit,
            where={"$and": [{"user_id": user_id}, {"index_key": {"$in": keys}}]}, include=["metadatas", "distances"])
        by_id = {c.id: c for c in rows}
        for meta, distance in zip(result["metadatas"][0], result["distances"][0]):
            c = by_id.get(meta["chunk_id"])
            if c:
                vectors.append({**as_result(c, valid[c.page_id].title), "distance": distance})
    except Exception:
        import logging
        logging.getLogger(__name__).exception("笔记向量检索不可用，使用关键词候选")
    return vectors, keyword


async def scope_fingerprint(db, user_id, scope):
    import hashlib
    pages = await resolve_scope(db, user_id, scope)
    states = (await db.scalars(select(NoteIndexState).where(NoteIndexState.page_id.in_([p.id for p in pages])))).all() if pages else []
    indexed = {s.page_id: s.indexed_revision for s in states}
    return hashlib.sha256(repr(sorted((p.id, p.revision, indexed.get(p.id)) for p in pages)).encode()).hexdigest()[:24]


async def filter_live_sources(db, user_id, chunks, scope):
    """Revalidate cached/persisted references before sending any text to the model."""
    from models.knowledge import KnowledgeDocument, KnowledgeChunk
    pages = {p.id: p for p in await eligible_pages(db, user_id, scope)}
    from models.knowledge_task import KnowledgeTask
    from sqlalchemy import func
    latest = select(func.max(KnowledgeTask.id)).where(KnowledgeTask.document_id.is_not(None)).group_by(KnowledgeTask.document_id)
    busy = select(KnowledgeTask.document_id).where(KnowledgeTask.id.in_(latest), KnowledgeTask.document_id.is_not(None), KnowledgeTask.status.in_(['queued','processing','failed','cancelled','needs_attention']))
    docs = {d.id for d in (await db.scalars(select(KnowledgeDocument).where(KnowledgeDocument.user_id == user_id, KnowledgeDocument.id.not_in(busy)))).all()}
    include_files = scope is None or scope.type in {"all", "files"}
    result = []
    for item in chunks:
        if item.get("source_type", "file") == "page":
            page = pages.get(item.get("page_id"))
            if page and page.revision == item.get("source_revision"):
                result.append(item)
        elif include_files and item.get("document_id") in docs:
            chunk = await db.get(KnowledgeChunk, item.get("chunk_id"))
            if chunk and chunk.document_id == item.get("document_id"):
                result.append(item)
    return result
