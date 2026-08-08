from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from models.knowledge_graph import KnowledgeEntity, KnowledgeRelation


async def get_or_create_entity(
    db: AsyncSession,
    user_id: int,
    name: str,
    entity_type: str,
    description: str | None = None
) -> KnowledgeEntity:
    # 同一个用户下，名称相同的实体复用，不重复创建
    stmt = select(KnowledgeEntity).where(
        KnowledgeEntity.user_id == user_id,
        KnowledgeEntity.name == name
    )

    result = await db.execute(stmt)
    entity = result.scalar_one_or_none()

    if entity is not None:
        return entity

    entity = KnowledgeEntity(
        user_id=user_id,
        name=name,
        entity_type=entity_type,
        description=description
    )

    db.add(entity)
    await db.flush()

    return entity

#保存
async def save_chunk_graph(
    db: AsyncSession,
    user_id: int,
    document_id: int,
    chunk_id: int,
    graph: dict
):
    entity_map = {}

    for item in graph.get("entities", []):
        name = item.get("name", "").strip()

        if not name:
            continue

        entity = await get_or_create_entity(
            db=db,
            user_id=user_id,
            name=name,
            entity_type=item.get("entity_type", "其他"),
            description=item.get("description")
        )

        entity_map[name] = entity

    relation_count = 0

    for item in graph.get("relations", []):
        source_name = item.get("source", "").strip()
        target_name = item.get("target", "").strip()

        source_entity = entity_map.get(source_name)
        target_entity = entity_map.get(target_name)

        # 模型返回了不存在的实体时，跳过这条错误关系
        if source_entity is None or target_entity is None:
            continue

        relation = KnowledgeRelation(
            user_id=user_id,
            source_entity_id=source_entity.id,
            target_entity_id=target_entity.id,
            relation_type=item.get("relation_type", "关联"),
            document_id=document_id,
            chunk_id=chunk_id
        )

        db.add(relation)
        relation_count += 1

    # 不要在这里 commit，上传接口最后统一 commit
    return {
        "entity_count": len(entity_map),
        "relation_count": relation_count
    }


async def find_entities_by_names(
    db: AsyncSession,
    user_id: int,
    names: list[str]
) -> list[KnowledgeEntity]:
    """按当前用户和实体名称查找问题涉及的图谱节点。"""
    names = list(dict.fromkeys(name.strip() for name in names if name.strip()))
    if not names:
        return []

    stmt = select(KnowledgeEntity).where(
        KnowledgeEntity.user_id == user_id,
        KnowledgeEntity.name.in_(names)
    )
    result = await db.execute(stmt)
    return result.scalars().all()


async def get_entity_relations(
    db: AsyncSession,
    user_id: int,
    entity_ids: list[int]
) -> list[dict]:
    """查询实体的一跳关系，并同时返回关系两端的名称。"""
    if not entity_ids:
        return []

    source_entity = aliased(KnowledgeEntity)
    target_entity = aliased(KnowledgeEntity)

    stmt = (
        select(
            KnowledgeRelation,
            source_entity.name.label("source_name"),
            target_entity.name.label("target_name")
        )
        .join(
            source_entity,
            KnowledgeRelation.source_entity_id == source_entity.id
        )
        .join(
            target_entity,
            KnowledgeRelation.target_entity_id == target_entity.id
        )
        .where(
            KnowledgeRelation.user_id == user_id,
            or_(
                KnowledgeRelation.source_entity_id.in_(entity_ids),
                KnowledgeRelation.target_entity_id.in_(entity_ids)
            )
        )
        .limit(30)
    )

    result = await db.execute(stmt)
    return [
        {
            "source": source_name,
            "target": target_name,
            "relation_type": relation.relation_type,
            "document_id": relation.document_id,
            "chunk_id": relation.chunk_id
        }
        for relation, source_name, target_name in result.all()
    ]
