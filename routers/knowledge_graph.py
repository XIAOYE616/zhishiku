"""知识图谱查询接口:给桌面端和手机端 3D 图谱用。"""
from fastapi import APIRouter, Depends, HTTPException, Query
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from crud.knowledge_graph import (
    MAX_GRAPH_NODES,
    entity_detail,
    graph_document_count,
    load_graph,
)
from dependencies.auth import get_current_user
from models.knowledge import KnowledgeDocument
from models.user import User

router = APIRouter(prefix="/api/knowledge/graph", tags=["knowledge-graph"])


async def _ensure_document(db: AsyncSession, user_id: int, document_id: int) -> None:
    exists = await db.scalar(
        select(KnowledgeDocument.id).where(
            KnowledgeDocument.id == document_id,
            KnowledgeDocument.user_id == user_id,
        )
    )
    if exists is None:
        raise HTTPException(status_code=404, detail="资料不存在或无权访问")


@router.get("")
async def get_graph(
    document_id: int | None = Query(default=None, ge=1),
    entity_type: str | None = Query(default=None, max_length=50),
    min_degree: int = Query(default=1, ge=0, le=100),
    limit: int = Query(default=MAX_GRAPH_NODES, ge=10, le=MAX_GRAPH_NODES),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if document_id is not None:
        await _ensure_document(db, current_user.userid, document_id)

    graph = await load_graph(
        db,
        user_id=current_user.userid,
        document_id=document_id,
        entity_type=entity_type,
        min_degree=min_degree,
        limit=limit,
    )
    return graph


@router.get("/stats")
async def get_graph_stats(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return await graph_document_count(db, current_user.userid)


@router.get("/entities/{entity_id}")
async def get_entity(
    entity_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    detail = await entity_detail(db, current_user.userid, entity_id)
    if detail is None:
        raise HTTPException(status_code=404, detail="实体不存在或无权访问")
    return detail


@router.get("/documents/{document_id}")
async def get_document_graph(
    document_id: int,
    limit: int = Query(default=200, ge=10, le=MAX_GRAPH_NODES),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await _ensure_document(db, current_user.userid, document_id)
    return await load_graph(
        db,
        user_id=current_user.userid,
        document_id=document_id,
        limit=limit,
    )
