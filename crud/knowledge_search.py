from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.knowledge import KnowledgeChunk, KnowledgeDocument

#关键词搜索
async def search_chunks_by_keyword(
    db: AsyncSession,
    user_id: int,
    keyword: str,
    limit: int = 10
):
    stmt = (
        select(KnowledgeChunk, KnowledgeDocument.filename)
        .join(
            KnowledgeDocument,
            KnowledgeChunk.document_id == KnowledgeDocument.id
        )
        .where(
            KnowledgeDocument.user_id == user_id,

            # contains 会生成 SQL LIKE，
            # autoescape=True 会处理用户输入中的 % 和 _
            KnowledgeChunk.content.contains(
                keyword,
                autoescape=True
            )
        )
        .order_by(KnowledgeChunk.created_at.desc())
        .limit(limit)
    )

    result = await db.execute(stmt)

    return [
        {
            "document_id": chunk.document_id,
            "chunk_id": chunk.id,
            "filename": filename,
            "content": chunk.content
        }
        for chunk, filename in result.all()
    ]