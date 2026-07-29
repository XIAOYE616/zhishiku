from starlette.concurrency import run_in_threadpool

from services.embedding import embed_query
from services.vector_store import search_chunks

#用户问题
#-> embed_query(question)
#-> 问题向量
#-> search_chunks(...)
#-> 找到最相近的 3 个文本块
#-> 拼成一段字符串
#-> 之后交给 DeepSeek
async def retrieve_knowledge(
    user_id: int,
    question: str,
    limit: int = 5
) -> list[dict]:
    query_embedding = await run_in_threadpool(
        embed_query,
        question
    )

    chunks = await run_in_threadpool(
        search_chunks,
        user_id,
        query_embedding,
        limit
    )

    if not chunks:
        return []

    return chunks


def build_knowledge_context(chunks: list[dict]) -> str:
    """把已确认有效的检索块拼成发送给模型的知识库上下文。"""
    if not chunks:
        return ""

    context_parts = []

    for index, chunk in enumerate(chunks, start=1):
        context_parts.append(
            f"[资料 {index}]\n{chunk['content']}"
        )

    return "\n\n".join(context_parts)
