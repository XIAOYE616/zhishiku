import asyncio

import jieba
from sqlalchemy.ext.asyncio import AsyncSession

from crud.knowledge_search import search_chunks_by_keyword
from services.rag import retrieve_knowledge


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
    keywords = extract_keywords(question)

    vector_task = retrieve_knowledge(
        user_id,
        question,
        limit=limit
    )

    async def search_all_keywords() -> list[dict]:
        """同一个 AsyncSession 不能并发 execute，因此关键词查询必须依次执行。"""
        keyword_chunks = []

        for keyword in keywords:
            result_list = await search_chunks_by_keyword(
                db,
                user_id,
                keyword,
                limit
            )
            keyword_chunks.extend(result_list)

        return keyword_chunks

    # 向量检索不使用 db，可与这一组顺序数据库查询并行进行。
    vector_chunks, keyword_chunks = await asyncio.gather(
        vector_task,
        search_all_keywords()
    )

    return merge_with_rrf(
        vector_chunks,
        keyword_chunks,
        limit
    )
