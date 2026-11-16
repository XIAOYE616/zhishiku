"""Optional whole-record memory index, durable background intent and bounded recall."""
import asyncio
import logging
import os
import re
from dataclasses import dataclass
from datetime import datetime, timedelta
from sqlalchemy import select, update, func
from config.database import AsyncSessionLocal
from models.user_memory import UserMemory, UserMemoryIndex
from services.context_compressor import estimate_tokens

logger = logging.getLogger('uvicorn.error')
CONTEXT_BUDGET = int(os.getenv('MEMORY_ENHANCED_TOKEN_BUDGET', '2000'))
QUERY_TIMEOUT = float(os.getenv('MEMORY_ENHANCED_TIMEOUT', '3'))
MAX_DISTANCE = float(os.getenv('MEMORY_ENHANCED_MAX_DISTANCE', '0.55'))
if CONTEXT_BUDGET <= 0 or QUERY_TIMEOUT <= 0 or not 0 <= MAX_DISTANCE <= 2:
    raise ValueError('Invalid enhanced memory token budget, timeout or distance threshold')


def memory_collection():
    from services.vector_store import client
    return client.get_or_create_collection('user_memory_records', metadata={'hnsw:space': 'cosine'})


def vector_id(memory_id):
    return f'memory-{memory_id}'


def remove_vector(memory_id, content_hash=None):
    if content_hash:
        memory_collection().delete(where={'$and': [{'memory_id': memory_id}, {'content_hash': content_hash}]})
    else:
        memory_collection().delete(ids=[vector_id(memory_id)])


def index_record(memory_id, user_id, content_hash, content):
    from services.embedding import get_embedding_model, embed_texts
    from tokenizers import Tokenizer
    model = get_embedding_model()
    source = model.model.tokenizer
    limit = (source.truncation or {}).get('max_length', 512) - 8
    if limit < 16:
        raise ValueError('Embedding tokenizer input window is too small')
    tokenizer = Tokenizer.from_str(source.to_str())
    tokenizer.no_truncation()
    tokenizer.no_padding()
    ids = tokenizer.encode(content, add_special_tokens=False).ids
    mode, representation = 'full', content
    if len(ids) > limit:
        # One vector per record, no chunking. A bounded search preview is not
        # the authoritative text; retrieval always loads the full SQL original.
        mode = 'excerpt'
        head, tail = limit // 2, limit // 4
        representation = tokenizer.decode(ids[:head], skip_special_tokens=False) + '\n…\n' + tokenizer.decode(ids[-tail:], skip_special_tokens=False)
        while len(tokenizer.encode(representation, add_special_tokens=False).ids) > limit:
            head, tail = max(1, head // 2), max(1, tail // 2)
            representation = tokenizer.decode(ids[:head]) + '\n…\n' + tokenizer.decode(ids[-tail:])
    vector = embed_texts([representation])[0]
    memory_collection().upsert(ids=[vector_id(memory_id)], embeddings=[vector],
        documents=[representation], metadatas=[{'user_id': user_id, 'memory_id': memory_id,
        'content_hash': content_hash, 'representation': mode}])
    return mode


async def process_memory(memory_id, content_hash):
    async with AsyncSessionLocal() as db:
        memory, state = await db.get(UserMemory, memory_id), await db.get(UserMemoryIndex, memory_id)
        if not memory or not memory.protected or not memory.active or not state or memory.content_hash != content_hash or state.content_hash != content_hash:
            return 'superseded'
        claimed = await db.execute(update(UserMemoryIndex).where(
            UserMemoryIndex.memory_id == memory_id, UserMemoryIndex.content_hash == content_hash,
            UserMemoryIndex.status == 'queued').values(status='processing', updated_at=datetime.now()))
        if claimed.rowcount != 1:
            return state.status
        user_id, content = memory.user_id, memory.content
        await db.commit()
    try:
        mode = await asyncio.to_thread(index_record, memory_id, user_id, content_hash, content)
        async with AsyncSessionLocal() as db:
            memory = await db.scalar(select(UserMemory).where(UserMemory.id == memory_id).with_for_update())
            state = await db.get(UserMemoryIndex, memory_id)
            if not memory or not memory.protected or not memory.active or memory.content_hash != content_hash or not state or state.content_hash != content_hash:
                await db.rollback()
                await asyncio.to_thread(remove_vector, memory_id, content_hash)
                return 'superseded'
            state.status, state.error, state.representation, state.updated_at = 'ready', None, mode, datetime.now()
            await db.commit()
        return 'ready'
    except Exception:
        logger.exception('memory indexing failed memory_id=%s', memory_id)
        async with AsyncSessionLocal() as db:
            await db.execute(update(UserMemoryIndex).where(UserMemoryIndex.memory_id == memory_id,
                UserMemoryIndex.content_hash == content_hash).values(status='failed', error='记忆索引失败，原文已保留', updated_at=datetime.now()))
            await db.commit()
        return 'failed'


async def dispatch_pending():
    from worker.tasks import process_memory_task
    now = datetime.now()
    async with AsyncSessionLocal() as db:
        await db.execute(update(UserMemoryIndex).where(UserMemoryIndex.status.in_(['queued', 'processing']),
            UserMemoryIndex.attempts >= 5, UserMemoryIndex.dispatched_at < now - timedelta(seconds=300)
        ).values(status='failed', error='索引任务多次未完成，请关闭后重新开启记忆增强以重试'))
        rows = (await db.execute(select(UserMemoryIndex).join(UserMemory, UserMemory.id == UserMemoryIndex.memory_id).where(
            UserMemory.protected.is_(True), UserMemory.active.is_(True), UserMemoryIndex.status != 'ready', UserMemoryIndex.attempts < 5
        ).limit(50).with_for_update(skip_locked=True))).scalars().all()
        jobs = []
        for state in rows:
            wait = 300 if state.status == 'processing' else 60
            if (now - (state.dispatched_at or datetime.min)).total_seconds() < wait:
                continue
            state.dispatched_at, state.attempts, state.status = now, state.attempts + 1, 'queued'
            jobs.append((state.memory_id, state.content_hash))
        await db.commit()
    for memory_id, content_hash in jobs:
        try:
            await asyncio.to_thread(process_memory_task.apply_async, args=[memory_id, content_hash], retry=False)
        except Exception:
            logger.warning('memory broker unavailable; durable intent retained memory_id=%s', memory_id)
            async with AsyncSessionLocal() as db:
                await db.execute(update(UserMemoryIndex).where(UserMemoryIndex.memory_id == memory_id,
                    UserMemoryIndex.content_hash == content_hash, UserMemoryIndex.status == 'queued').values(
                    status='failed', error='索引队列不可用，正在有限重试；原文已保留'))
                await db.commit()


async def reconciliation_loop():
    while True:
        try:
            await dispatch_pending()
        except Exception:
            logger.exception('memory indexing reconciliation failed')
        await asyncio.sleep(15)


@dataclass
class MemoryRecall:
    context: str
    sources: list
    status: str


def _query(user_id, question):
    from services.embedding import embed_query
    collection = memory_collection()
    result = collection.query(query_embeddings=[embed_query(question)], n_results=8,
        where={'user_id': user_id}, include=['metadatas', 'distances'])
    return [(meta['memory_id'], meta['content_hash']) for meta, distance in
            zip(result['metadatas'][0], result['distances'][0]) if distance <= MAX_DISTANCE]


def pack_memories(rows, status):
    lines, sources, seen = [], [], set()
    skipped = False
    for row in rows[:6]:
        if row.id in seen:
            continue
        seen.add(row.id)
        created = row.created_at.isoformat() if row.created_at else ''
        text = f'[记忆#{row.id} · {"当前有效" if row.active else "历史版本，已失效"} · 用户保存于{created}]\n{row.content}'
        if estimate_tokens('\n\n'.join(lines + [text])) > CONTEXT_BUDGET:
            skipped = True
            sources.append({'source_type': 'memory', 'filename': f'记忆 #{row.id}', 'memory_id': row.id,
                'content_hash': row.content_hash, 'loaded': False, 'excerpt': '原文超过本轮记忆预算，未载入模型。可以查看完整原文。', 'created_at': created})
            continue
        lines.append(text)
        sources.append({'source_type': 'memory', 'filename': f'记忆 #{row.id}', 'memory_id': row.id,
            'content_hash': row.content_hash, 'loaded': True, 'excerpt': row.content[:120], 'created_at': created})
    if skipped:
        status = 'partial'
        notice = '部分记忆正文因本轮Token预算不足而未载入，不得凭检索预览推断其细节；需要时请用户指定记录或查看原文。'
        if estimate_tokens('\n\n'.join(lines + [notice])) <= CONTEXT_BUDGET:
            lines.append(notice)
    return MemoryRecall('\n\n'.join(lines), sources, status)


async def recall_memories(db, user_id, question):
    """No LLM calls. SQL ownership/hash checks also protect against stale vectors."""
    direct_ids = [int(value) for value in re.findall(r'(?:记忆|记录)\s*#\s*(\d{1,18})(?!\d)', question)][:6]
    if direct_ids:
        rows = (await db.execute(select(UserMemory).where(UserMemory.user_id == user_id,
            UserMemory.id.in_(direct_ids)))).scalars().all()
        return pack_memories(rows, 'ready' if rows else 'no_match')
    recent = (await db.execute(select(UserMemory).where(UserMemory.user_id == user_id,
        UserMemory.protected.is_(True),UserMemory.active.is_(True)).order_by(UserMemory.created_at.desc(), UserMemory.id.desc()).limit(3))).scalars().all()
    counts = dict((await db.execute(select(UserMemoryIndex.status, func.count()).select_from(UserMemoryIndex).join(UserMemory,
        UserMemory.id == UserMemoryIndex.memory_id).where(UserMemory.user_id == user_id,
        UserMemory.protected.is_(True),UserMemory.active.is_(True), UserMemoryIndex.content_hash == UserMemory.content_hash).group_by(UserMemoryIndex.status))).all())
    ready = counts.get('ready', 0)
    if not ready:
        status = 'indexing' if counts.get('queued', 0) + counts.get('processing', 0) else 'unavailable' if counts.get('failed', 0) else 'empty'
        return pack_memories(recent, status)
    try:
        matches = await asyncio.wait_for(asyncio.to_thread(_query, user_id, question), timeout=QUERY_TIMEOUT)
    except Exception:
        logger.warning('memory recall unavailable; using recent SQL originals', exc_info=True)
        return pack_memories(recent, 'unavailable')
    ids = [memory_id for memory_id, _ in matches]
    valid = (await db.execute(select(UserMemory).join(UserMemoryIndex, UserMemoryIndex.memory_id == UserMemory.id).where(
        UserMemory.id.in_(ids), UserMemory.user_id == user_id, UserMemory.protected.is_(True),UserMemory.active.is_(True),
        UserMemoryIndex.status == 'ready', UserMemoryIndex.content_hash == UserMemory.content_hash))).scalars().all() if ids else []
    by_id = {row.id: row for row in valid}
    ranked = [by_id[mid] for mid, digest in matches if mid in by_id and by_id[mid].content_hash == digest]
    return pack_memories(ranked + list(recent), 'ready' if ranked else 'no_match')
