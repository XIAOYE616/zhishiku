import asyncio
import re

import jieba
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from crud.knowledge_search import search_chunks_by_keyword
from services import rag_metrics
from services.rag import retrieve_knowledge
from starlette.concurrency import run_in_threadpool
from services.cache import get_rag_cache, set_rag_cache
from services.reranker import rerank_chunks
from services.note_search import note_candidates, scope_fingerprint, filter_live_sources
from services.knowledge_revision import snapshot_revision


RRF_K = 60  # RRF算法的平滑参数，K越小排名影响越大
                     # 60是业界常用值，被广泛验证效果好

# 一个文档最多占几个最终名额:防止 5 条全部来自同一篇长文档
MAX_CHUNKS_PER_DOCUMENT = 2
# 缓存版本:切分/检索逻辑改了就要换版本,否则会读到旧结构的缓存
SCOPE_VERSION = "rrf60-rerank-v6-kb-generation"

STOP_WORDS = {   # 停用词集合：这些词对检索没有帮助
    "什么", "怎么", "如何", "为什么",
    "一下", "请问", "这个", "那个",
    "可以", "帮我", "有关"
}


def extract_keywords(question: str) -> list[str]:
    words = jieba.lcut(question)      # ① 中文分词

    keywords = []
    for word in words:
        word = word.strip()           # ② 去空格

        if len(word) < 2:             # ③ 单字过滤掉
            continue

        if word in STOP_WORDS:        # ④ 停用词过滤掉
            continue

        if word not in keywords:      # ⑤ 去重
            keywords.append(word)

    return keywords[:5]               # ⑥ 最多取5个



def merge_with_rrf(
    vector_chunks: list[dict],    # 向量检索结果
    keyword_chunks: list[dict],   # 关键词检索结果（已合并所有关键词）
    limit: int = 5                # 最终返回几条
) -> list[dict]:
    merged = {}

    def add_results(chunks: list[dict], source: str):
        unique = {}
        for chunk in chunks:
            unique.setdefault((chunk.get('source_type','file'),chunk['chunk_id']),chunk)
        for rank, chunk in enumerate(unique.values(), start=1):
            chunk_id = (chunk.get("source_type", "file"), chunk["chunk_id"])

            if chunk_id not in merged:
                merged[chunk_id] = {
                    **chunk,
                    "rrf_score": 0,
                    "matched_by": []
                }

            merged[chunk_id]["rrf_score"] += 1 / (RRF_K + rank)  # RRF公式

            if source not in merged[chunk_id]["matched_by"]:
                merged[chunk_id]["matched_by"].append(source)

    add_results(vector_chunks, "vector")
    add_results(keyword_chunks, "keyword")

    results = list(merged.values())
    results.sort(
        key=lambda item: item["rrf_score"],
        reverse=True
    )

    return results[:limit]


async def _keyword_results(
    db: AsyncSession,
    user_id: int,
    keywords: list[str],
    limit: int
) -> list[dict]:
    """每个关键词各查一次。

    同一个 ``AsyncSession`` 不能被并发使用,所以并发时给每个关键词开一个
    独立会话(共用同一个引擎/连接池);拿不到引擎就退回串行。
    """
    if not keywords:
        return []

    bind = getattr(db, "bind", None)
    if bind is None:
        results: list[dict] = []
        for keyword in keywords:
            results.extend(
                await search_chunks_by_keyword(db, user_id, keyword, limit)
            )
        return results

    factory = async_sessionmaker(bind, expire_on_commit=False)

    async def one(keyword: str) -> list[dict]:
        try:
            async with factory() as session:
                return await search_chunks_by_keyword(
                    session, user_id, keyword, limit
                )
        except Exception:  # 单路失败不影响整体检索
            return []

    lists = await asyncio.gather(*(one(keyword) for keyword in keywords))
    return [chunk for chunks in lists for chunk in chunks]


def query_identifiers(question):
    return list(dict.fromkeys(re.findall(r'(?<![A-Za-z0-9])[A-Za-z][A-Za-z0-9_.:/-]*\d[A-Za-z0-9_.:/-]*(?![A-Za-z0-9])',question)))[:5]


def identifier_matches(chunk, identifiers):
    text=' '.join(str(chunk.get(key) or '') for key in ('content','filename','heading_path'))
    return sum(bool(re.search(r'(?<![A-Za-z0-9])'+re.escape(value)+r'(?![A-Za-z0-9])',text,re.I)) for value in identifiers)


def diversify(
    chunks: list[dict],
    limit: int,
    per_document: int = MAX_CHUNKS_PER_DOCUMENT
) -> list[dict]:
    """同一个文档最多占几个名额,剩下的位置再按分数补齐。"""
    if not chunks:
        return []

    kept: list[dict] = []
    counts: dict[int, int] = {}
    for chunk in chunks:
        document_id = (chunk.get("source_type", "file"), chunk.get("page_id") or chunk.get("document_id"))
        if counts.get(document_id, 0) >= per_document:
            continue
        kept.append(chunk)
        counts[document_id] = counts.get(document_id, 0) + 1
        if len(kept) >= limit:
            return kept

    seen = {
        (chunk.get("source_type", "file"), chunk.get("chunk_id"))
        for chunk in kept
    }
    for chunk in chunks:
        key = (chunk.get("source_type", "file"), chunk.get("chunk_id"))
        if key in seen:
            continue
        kept.append(chunk)
        if len(kept) >= limit:
            break
    return kept[:limit]


async def hybrid_search(
    db: AsyncSession,
    user_id: int,
    question: str,
    limit: int = 5,
    scope=None
) -> list[dict]:
    if limit <= 0 or not question.strip():
        return []
    include_files = scope is None or scope.type in {"files", "all"}
    revision=await snapshot_revision(db,user_id)
    scope_key = None
    if scope is not None:
        fingerprint = await scope_fingerprint(db, user_id, scope)
        scope_key = f"{SCOPE_VERSION}:{scope.model_dump_json()}:{fingerprint}"
    # A small-limit request must not populate a truncated cache for a later,
    # larger-limit request using the same question and scope.
    scope_key = f"{scope_key or SCOPE_VERSION}:kb_revision={revision}:limit={limit}"

    trace = rag_metrics.start(
        "hybrid_search",
        user_id=user_id,
        kb_revision=revision,
        question_hash=rag_metrics.question_hash(question),
    )

    #redis 缓存命中，直接返回缓存结果
    cached_chunks = await get_rag_cache(
        user_id,
        question, scope_key
    )
    trace.mark("cache")

    if cached_chunks is not None:
        live = await filter_live_sources(db, user_id, cached_chunks, scope)
        if len(live) == len(cached_chunks):
            trace.done(cache="hit", chunks=len(live))
            print(
                f"RAG cache hit: user_id={user_id}, "
                f"chunk_count={len(live)}"
            )
            return live[:limit]

    # 先多召回一些候选文本，再交给 Rerank 精排。
    candidate_limit = max(limit * 3, 15)

    keywords = extract_keywords(question)

    vector_task = retrieve_knowledge(
        user_id,
        question,
        limit=candidate_limit
    ) if include_files else asyncio.sleep(0, result=[])

    keyword_task = _keyword_results(
        db, user_id, keywords, candidate_limit
    ) if include_files else asyncio.sleep(0, result=[])

    vector_chunks, keyword_chunks = await asyncio.gather(
        vector_task,
        keyword_task
    )
    trace.mark("recall")

    if scope is not None and scope.type != "files":
        note_vectors, note_keywords = await note_candidates(db, user_id, scope, question, keywords, candidate_limit)
        vector_chunks.extend(note_vectors)
        keyword_chunks.extend(note_keywords)

    # 先合并并保留更多候选，而不是立即截成最终 5 个。
    candidate_chunks = merge_with_rrf(
        vector_chunks,
        keyword_chunks,
        limit=candidate_limit
    )
    identifiers=query_identifiers(question)
    if identifiers:
        pinned={}
        for chunk in keyword_chunks+vector_chunks:
            if identifier_matches(chunk,identifiers):
                pinned.setdefault((chunk.get('source_type','file'),chunk['chunk_id']),chunk)
        ordered=list(pinned.values())+[c for c in candidate_chunks if (c.get('source_type','file'),c['chunk_id']) not in pinned]
        candidate_chunks=ordered[:candidate_limit]
    trace.mark("rrf")

    # Rerank 是同步 GPU 推理，放到线程池避免阻塞 FastAPI 事件循环。
    # 多留几条,给"同文档限流"留出替换余地。
    final_chunks = await run_in_threadpool(
        rerank_chunks,
        question,
        candidate_chunks,
        candidate_limit if identifiers else limit * 2
    )
    trace.mark("rerank")
    if identifiers:
        final_chunks.sort(key=lambda chunk:(identifier_matches(chunk,identifiers),chunk.get('rerank_score',0)),reverse=True)

    final_chunks = diversify(final_chunks, limit)
    final_chunks = await filter_live_sources(db, user_id, final_chunks, scope)

    await set_rag_cache(
        user_id,
        question,
        final_chunks, scope_key
    )

    trace.done(
        cache="miss",
        keywords=len(keywords),
        candidates=len(candidate_chunks),
        chunks=len(final_chunks),
        top_score=round(float(final_chunks[0].get("rerank_score", 0.0)), 3)
        if final_chunks else None,
    )
    print(
        f"RAG cache miss: user_id={user_id}, "
        f"chunk_count={len(final_chunks)}"
    )

    return final_chunks
