"""知识库集合(文件夹)与标签的读写。"""
from __future__ import annotations

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.knowledge import (
    DocumentTag,
    KnowledgeChunk,
    KnowledgeCollection,
    KnowledgeDocument,
)
from models.user import User


async def list_collections(db: AsyncSession, user_id: int) -> list[dict]:
    rows = await db.execute(
        select(
            KnowledgeCollection.id,
            KnowledgeCollection.name,
            func.count(KnowledgeDocument.id).label("document_count"),
        )
        .outerjoin(
            KnowledgeDocument,
            KnowledgeDocument.collection_id == KnowledgeCollection.id,
        )
        .where(KnowledgeCollection.user_id == user_id)
        .group_by(KnowledgeCollection.id)
        .order_by(KnowledgeCollection.created_at.asc())
    )
    return [
        {"id": row.id, "name": row.name, "document_count": int(row.document_count or 0)}
        for row in rows.all()
    ]


async def create_collection(
    db: AsyncSession, user_id: int, name: str
) -> KnowledgeCollection:
    cleaned = " ".join((name or "").split())[:80]
    if not cleaned:
        raise ValueError("集合名称不能为空")

    await db.scalar(select(User).where(User.userid == user_id).with_for_update())

    exists = await db.scalar(
        select(KnowledgeCollection.id).where(
            KnowledgeCollection.user_id == user_id,
            KnowledgeCollection.name == cleaned,
        ).with_for_update()
    )
    if exists is not None:
        raise ValueError("已经有同名集合了")

    collection = KnowledgeCollection(user_id=user_id, name=cleaned)
    db.add(collection)
    await db.flush()
    return collection


async def rename_collection(
    db: AsyncSession, user_id: int, collection_id: int, name: str
) -> KnowledgeCollection:
    await db.scalar(select(User).where(User.userid == user_id).with_for_update())
    collection = await _get_collection(db, user_id, collection_id)
    cleaned = " ".join((name or "").split())[:80]
    if not cleaned:
        raise ValueError("集合名称不能为空")
    duplicate = await db.scalar(
        select(KnowledgeCollection.id).where(
            KnowledgeCollection.user_id == user_id,
            KnowledgeCollection.name == cleaned,
            KnowledgeCollection.id != collection_id,
        ).with_for_update()
    )
    if duplicate is not None:
        raise ValueError("已经有同名集合了")
    collection.name = cleaned
    await db.flush()
    return collection


async def delete_collection(db: AsyncSession, user_id: int, collection_id: int) -> None:
    """删除集合,里面的资料变成"未分类",不会被删掉。"""
    collection = await _get_collection(db, user_id, collection_id)
    await db.execute(
        KnowledgeDocument.__table__.update()
        .where(
            KnowledgeDocument.user_id == user_id,
            KnowledgeDocument.collection_id == collection_id,
        )
        .values(collection_id=None)
    )
    await db.delete(collection)


async def _get_collection(
    db: AsyncSession, user_id: int, collection_id: int
) -> KnowledgeCollection:
    collection = await db.scalar(
        select(KnowledgeCollection).where(
            KnowledgeCollection.id == collection_id,
            KnowledgeCollection.user_id == user_id,
        )
    )
    if collection is None:
        raise LookupError("集合不存在或无权访问")
    return collection


async def set_document_collection(
    db: AsyncSession,
    user_id: int,
    document_id: int,
    collection_id: int | None,
) -> None:
    document = await _get_document(db, user_id, document_id)
    if collection_id is not None:
        await _get_collection(db, user_id, collection_id)
    document.collection_id = collection_id
    await db.flush()


async def _get_document(
    db: AsyncSession, user_id: int, document_id: int
) -> KnowledgeDocument:
    document = await db.scalar(
        select(KnowledgeDocument).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.user_id == user_id,
        )
    )
    if document is None:
        raise LookupError("资料不存在或无权访问")
    return document


async def set_document_tags(
    db: AsyncSession, user_id: int, document_id: int, tags: list[str]
) -> list[str]:
    await _get_document(db, user_id, document_id)
    cleaned: list[str] = []
    for tag in tags:
        value = " ".join((tag or "").split())[:40]
        if value and value not in cleaned:
            cleaned.append(value)

    await db.execute(delete(DocumentTag).where(DocumentTag.document_id == document_id))
    for tag in cleaned[:12]:
        db.add(DocumentTag(document_id=document_id, tag=tag))
    await db.flush()
    return cleaned


async def tags_for_documents(
    db: AsyncSession, document_ids: list[int]
) -> dict[int, list[str]]:
    if not document_ids:
        return {}
    rows = await db.execute(
        select(DocumentTag.document_id, DocumentTag.tag).where(
            DocumentTag.document_id.in_(document_ids)
        )
    )
    result: dict[int, list[str]] = {}
    for document_id, tag in rows.all():
        result.setdefault(document_id, []).append(tag)
    return result


async def count_documents(db: AsyncSession, user_id: int) -> dict:
    total = await db.scalar(
        select(func.count(KnowledgeDocument.id)).where(
            KnowledgeDocument.user_id == user_id
        )
    )
    chunks = await db.scalar(
        select(func.count(KnowledgeChunk.id))
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeChunk.document_id)
        .where(KnowledgeDocument.user_id == user_id)
    )
    return {"documents": int(total or 0), "chunks": int(chunks or 0)}
