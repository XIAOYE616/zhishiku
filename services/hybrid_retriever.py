import asyncio

import jieba
from sqlalchemy.ext.asyncio import AsyncSession

from crud.knowledge_search import search_chunks_by_keyword
from services.rag import retrieve_knowledge
from starlette.concurrency import run_in_threadpool
from services.cache import get_rag_cache, set_rag_cache
from services.reranker import rerank_chunks


RRF_K = 60  # RRF算法的平滑参数，K越小排名影响越大
                     # 60是业界常用值，被广泛验证效果好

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
        for rank, chunk in enumerate(chunks, start=1):
            chunk_id = chunk["chunk_id"]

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


async def hybrid_search(
    db: AsyncSession,
    user_id: int,
    question: str,
    limit: int = 5
) -> list[dict]:
    #redis 缓存命中，直接返回缓存结果
    cached_chunks = await get_rag_cache(
        user_id,
        question
    )

    if cached_chunks is not None:
        print(
            f"RAG cache hit: user_id={user_id}, "
            f"chunk_count={len(cached_chunks)}"
        )
        return cached_chunks[:limit]
    # 先多召回一些候选文本，再交给 Rerank 精排。
    candidate_limit = max(limit * 3, 15)

    keywords = extract_keywords(question)

    vector_task = retrieve_knowledge(
        user_id,
        question,
        limit=candidate_limit
    )

    async def search_all_keywords() -> list[dict]:
        keyword_chunks = []

        for keyword in keywords:
            result_list = await search_chunks_by_keyword(
                db,
                user_id,
                keyword,
                candidate_limit
            )
            keyword_chunks.extend(result_list)

        return keyword_chunks

    vector_chunks, keyword_chunks = await asyncio.gather(
        vector_task,
        search_all_keywords()
    )

    # 先合并并保留 15 个候选，而不是立即截成最终 5 个。
    candidate_chunks = merge_with_rrf(
        vector_chunks,
        keyword_chunks,
        limit=candidate_limit
    )

    # Rerank 是同步 GPU 推理，放到线程池避免阻塞 FastAPI 事件循环。
    final_chunks = await run_in_threadpool(
        rerank_chunks,
        question,
        candidate_chunks,
        limit
    )

    await set_rag_cache(
        user_id,
        question,
        final_chunks
    )

    print(
        f"RAG cache miss: user_id={user_id}, "
        f"chunk_count={len(final_chunks)}"
    )

    return final_chunks
