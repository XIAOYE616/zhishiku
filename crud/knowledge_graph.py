"""知识图谱的读写:实体归一化、关系去重、实体与出处关联、图查询。"""
from __future__ import annotations

from collections import defaultdict

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from models.knowledge import KnowledgeChunk, KnowledgeDocument
from models.knowledge_graph import (
    KnowledgeEntity,
    KnowledgeEntityAlias,
    KnowledgeEntityDocument,
    KnowledgeRelation,
)
from services.entity_naming import display_name, normalize_entity_name
from services.graph_community import community_summary, label_propagation

RELATION_TYPES = ("使用", "依赖", "属于", "调用", "关联")
MAX_GRAPH_NODES = 500
MAX_GRAPH_RELATIONS = 20000


def normalize_relation_type(value: str | None) -> str:
    text = (value or "").strip()
    if not text:
        return "关联"
    for known in RELATION_TYPES:
        if known in text:
            return known
    return text[:20]


async def get_or_create_entity(
    db: AsyncSession,
    user_id: int,
    name: str,
    entity_type: str,
    description: str | None = None,
) -> KnowledgeEntity | None:
    """按归一化名字复用实体,并把新写法记成别名。"""
    normalized = normalize_entity_name(name)
    if not normalized:
        return None

    stmt = select(KnowledgeEntity).where(
        KnowledgeEntity.user_id == user_id,
        KnowledgeEntity.normalized_name == normalized,
    )
    entity = (await db.execute(stmt)).scalars().first()

    shown = display_name(name)

    if entity is None:
        entity = KnowledgeEntity(
            user_id=user_id,
            name=shown[:100],
            normalized_name=normalized[:100],
            entity_type=(entity_type or "其他")[:50],
            description=description,
            mention_count=0,
        )
        db.add(entity)
        await db.flush()
        return entity

    # 旧数据没有归一化名字时补上
    if not entity.normalized_name:
        entity.normalized_name = normalized[:100]
    # 名字写法不同就记别名,方便以后按别名也能命中
    if shown and shown != entity.name:
        await _remember_alias(db, user_id, entity.id, shown)
    if description and not entity.description:
        entity.description = description
    return entity


async def _remember_alias(
    db: AsyncSession,
    user_id: int,
    entity_id: int,
    alias: str,
) -> None:
    key = normalize_entity_name(alias)
    if not key:
        return
    exists = await db.execute(
        select(KnowledgeEntityAlias.id).where(
            KnowledgeEntityAlias.user_id == user_id,
            KnowledgeEntityAlias.alias == key,
        )
    )
    if exists.first() is not None:
        return
    db.add(
        KnowledgeEntityAlias(
            user_id=user_id,
            entity_id=entity_id,
            alias=key,
        )
    )


async def save_chunk_graph(
    db: AsyncSession,
    user_id: int,
    document_id: int,
    chunk_id: int,
    graph: dict,
) -> dict:
    """保存一个文本块抽出的实体与关系。"""
    entity_map: dict[str, KnowledgeEntity] = {}

    for item in graph.get("entities", []):
        if not isinstance(item, dict):
            continue
        name = (item.get("name") or "").strip()
        if not name:
            continue
        entity = await get_or_create_entity(
            db=db,
            user_id=user_id,
            name=name,
            entity_type=item.get("entity_type") or "其他",
            description=item.get("description"),
        )
        if entity is None:
            continue
        key = normalize_entity_name(name)
        if key in entity_map:
            continue
        entity_map[key] = entity
        entity.mention_count = (entity.mention_count or 0) + 1

    if not entity_map:
        return {"entity_count": 0, "relation_count": 0}

    await _link_entities_to_chunk(
        db, user_id, document_id, chunk_id, [e.id for e in entity_map.values()]
    )

    relation_count = await _save_relations(
        db, user_id, document_id, chunk_id, entity_map, graph.get("relations", [])
    )

    return {"entity_count": len(entity_map), "relation_count": relation_count}


async def _link_entities_to_chunk(
    db: AsyncSession,
    user_id: int,
    document_id: int,
    chunk_id: int,
    entity_ids: list[int],
) -> None:
    if not entity_ids:
        return
    existing = await db.execute(
        select(KnowledgeEntityDocument.entity_id).where(
            KnowledgeEntityDocument.chunk_id == chunk_id,
            KnowledgeEntityDocument.entity_id.in_(entity_ids),
        )
    )
    have = set(existing.scalars().all())
    for entity_id in entity_ids:
        if entity_id in have:
            continue
        db.add(
            KnowledgeEntityDocument(
                user_id=user_id,
                entity_id=entity_id,
                document_id=document_id,
                chunk_id=chunk_id,
            )
        )


async def _save_relations(
    db: AsyncSession,
    user_id: int,
    document_id: int,
    chunk_id: int,
    entity_map: dict[str, KnowledgeEntity],
    relations: list[dict],
) -> int:
    if not relations:
        return 0

    ids = [entity.id for entity in entity_map.values()]
    existing_rows = await db.execute(
        select(
            KnowledgeRelation.source_entity_id,
            KnowledgeRelation.target_entity_id,
            KnowledgeRelation.relation_type,
            KnowledgeRelation.document_id,
            KnowledgeRelation.chunk_id,
        ).where(
            KnowledgeRelation.user_id == user_id,
            KnowledgeRelation.source_entity_id.in_(ids),
            KnowledgeRelation.target_entity_id.in_(ids),
        )
    )
    # 去重键带上出处:同一条关系出现在不同资料/文本块时,各自保留一行,
    # 否则按文档筛选图谱时后一篇会查不到关系。
    seen = {(row[0], row[1], row[2], row[3], row[4]) for row in existing_rows.all()}
    count = 0

    for item in relations:
        if not isinstance(item, dict):
            continue
        source = entity_map.get(normalize_entity_name(item.get("source") or ""))
        target = entity_map.get(normalize_entity_name(item.get("target") or ""))
        if source is None or target is None or source.id == target.id:
            continue
        relation_type = normalize_relation_type(item.get("relation_type"))
        key = (source.id, target.id, relation_type, document_id, chunk_id)
        if key in seen:
            continue
        seen.add(key)
        db.add(
            KnowledgeRelation(
                user_id=user_id,
                source_entity_id=source.id,
                target_entity_id=target.id,
                relation_type=relation_type,
                document_id=document_id,
                chunk_id=chunk_id,
            )
        )
        count += 1
    return count


async def find_entities_by_names(
    db: AsyncSession,
    user_id: int,
    names: list[str],
    limit: int = 20,
) -> list[KnowledgeEntity]:
    """按名字找实体:先精确(归一化),再别名,最后模糊。"""
    normalized = []
    for name in names:
        key = normalize_entity_name(name)
        if key and key not in normalized:
            normalized.append(key)
    if not normalized:
        return []

    found: dict[int, KnowledgeEntity] = {}

    rows = await db.execute(
        select(KnowledgeEntity).where(
            KnowledgeEntity.user_id == user_id,
            KnowledgeEntity.normalized_name.in_(normalized),
        )
    )
    for entity in rows.scalars().all():
        found[entity.id] = entity

    alias_rows = await db.execute(
        select(KnowledgeEntity).join(
            KnowledgeEntityAlias,
            KnowledgeEntityAlias.entity_id == KnowledgeEntity.id,
        ).where(
            KnowledgeEntity.user_id == user_id,
            KnowledgeEntityAlias.alias.in_(normalized),
        )
    )
    for entity in alias_rows.scalars().all():
        found[entity.id] = entity

    if len(found) < limit:
        for key in normalized:
            if len(key) < 2:
                continue
            fuzzy_rows = await db.execute(
                select(KnowledgeEntity).where(
                    KnowledgeEntity.user_id == user_id,
                    KnowledgeEntity.normalized_name.like(f"%{key}%"),
                ).limit(limit - len(found))
            )
            for entity in fuzzy_rows.scalars().all():
                found[entity.id] = entity
            if len(found) >= limit:
                break

    return list(found.values())[:limit]


async def get_entity_relations(
    db: AsyncSession,
    user_id: int,
    entity_ids: list[int],
    limit: int = 30,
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
        .limit(limit)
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


async def load_graph(
    db: AsyncSession,
    user_id: int,
    document_id: int | None = None,
    entity_type: str | None = None,
    min_degree: int = 1,
    limit: int = MAX_GRAPH_NODES,
) -> dict:
    """给可视化用的图数据:节点 / 边 / 社群。"""
    entity_stmt = select(
        KnowledgeEntity.id,
        KnowledgeEntity.name,
        KnowledgeEntity.entity_type,
        KnowledgeEntity.description,
        KnowledgeEntity.mention_count,
    ).where(KnowledgeEntity.user_id == user_id)

    if entity_type:
        entity_stmt = entity_stmt.where(KnowledgeEntity.entity_type == entity_type)

    if document_id is not None:
        entity_stmt = entity_stmt.join(
            KnowledgeEntityDocument,
            KnowledgeEntityDocument.entity_id == KnowledgeEntity.id,
        ).where(KnowledgeEntityDocument.document_id == document_id).distinct()

    entity_rows = (await db.execute(entity_stmt)).all()
    if not entity_rows:
        return _empty_graph(document_id)

    meta = {row.id: row for row in entity_rows}
    keep_ids = set(meta)

    relation_stmt = select(
        KnowledgeRelation.source_entity_id,
        KnowledgeRelation.target_entity_id,
        KnowledgeRelation.relation_type,
    ).where(
        KnowledgeRelation.user_id == user_id,
        KnowledgeRelation.source_entity_id.in_(keep_ids),
        KnowledgeRelation.target_entity_id.in_(keep_ids),
    )
    if document_id is not None:
        relation_stmt = relation_stmt.where(KnowledgeRelation.document_id == document_id)
    relation_rows = (await db.execute(relation_stmt.limit(MAX_GRAPH_RELATIONS))).all()

    weights: dict[tuple[int, int], int] = defaultdict(int)
    types: dict[tuple[int, int], set[str]] = defaultdict(set)
    neighbours: dict[int, set[int]] = defaultdict(set)

    for source, target, relation_type in relation_rows:
        if source == target:
            continue
        key = (source, target) if source < target else (target, source)
        weights[key] += 1
        types[key].add(relation_type or "关联")
        neighbours[source].add(target)
        neighbours[target].add(source)

    degree = {node_id: len(neighbours.get(node_id, ())) for node_id in keep_ids}

    ranked = sorted(keep_ids, key=lambda node_id: (-degree[node_id], node_id))
    if min_degree > 1:
        ranked = [node_id for node_id in ranked if degree[node_id] >= min_degree]
    truncated = len(ranked) > limit
    selected = ranked[:limit]
    selected_set = set(selected)

    links = [
        {
            "source": str(source),
            "target": str(target),
            "type": "/".join(sorted(types[(source, target)])),
            "weight": weights[(source, target)],
        }
        for (source, target) in weights
        if source in selected_set and target in selected_set
    ]

    edge_tuples = [
        (str(source), str(target), float(weights[(source, target)]))
        for (source, target) in weights
        if source in selected_set and target in selected_set
    ]
    names = {str(node_id): meta[node_id].name for node_id in selected}
    labels = label_propagation(
        [str(node_id) for node_id in selected], edge_tuples
    )

    palette = ["#4cc9f0", "#f72585", "#ffd166", "#06d6a0",
               "#b388ff", "#ff8fab", "#48cae4", "#f4a261"]
    communities = community_summary(labels, names)
    for community in communities:
        community["color"] = palette[community["id"] % len(palette)]

    nodes = [
        {
            "id": str(node_id),
            "name": meta[node_id].name,
            "type": meta[node_id].entity_type or "其他",
            "degree": degree[node_id],
            "mentions": meta[node_id].mention_count or 0,
            "community": labels.get(str(node_id), 0),
            "summary": meta[node_id].description or "",
        }
        for node_id in selected
    ]

    return {
        "nodes": nodes,
        "links": links,
        "communities": communities,
        "meta": {
            "document_id": document_id,
            "total_nodes": len(ranked),
            "returned_nodes": len(nodes),
            "returned_links": len(links),
            "truncated": truncated,
        },
    }


def _empty_graph(document_id: int | None) -> dict:
    return {
        "nodes": [],
        "links": [],
        "communities": [],
        "meta": {
            "document_id": document_id,
            "total_nodes": 0,
            "returned_nodes": 0,
            "returned_links": 0,
            "truncated": False,
        },
    }


async def entity_detail(
    db: AsyncSession,
    user_id: int,
    entity_id: int,
) -> dict | None:
    """单个实体:邻居 + 它出现在哪些资料片段。"""
    entity = (
        await db.execute(
            select(KnowledgeEntity).where(
                KnowledgeEntity.id == entity_id,
                KnowledgeEntity.user_id == user_id,
            )
        )
    ).scalars().first()
    if entity is None:
        return None

    relations = await get_entity_relations(db, user_id, [entity_id], limit=50)

    source_rows = await db.execute(
        select(
            KnowledgeEntityDocument.document_id,
            KnowledgeEntityDocument.chunk_id,
            KnowledgeDocument.filename,
            KnowledgeChunk.heading_path,
            KnowledgeChunk.page_no,
            KnowledgeChunk.content,
        )
        .join(KnowledgeDocument, KnowledgeDocument.id == KnowledgeEntityDocument.document_id)
        .join(KnowledgeChunk, KnowledgeChunk.id == KnowledgeEntityDocument.chunk_id)
        .where(
            KnowledgeEntityDocument.user_id == user_id,
            KnowledgeEntityDocument.entity_id == entity_id,
        )
        .limit(8)
    )

    sources = [
        {
            "document_id": row.document_id,
            "chunk_id": row.chunk_id,
            "filename": row.filename,
            "heading_path": row.heading_path,
            "page_no": row.page_no,
            "snippet": (row.content or "")[:180],
        }
        for row in source_rows.all()
    ]

    return {
        "id": str(entity.id),
        "name": entity.name,
        "type": entity.entity_type,
        "summary": entity.description or "",
        "mentions": entity.mention_count or 0,
        "relations": relations,
        "sources": sources,
    }


async def graph_document_count(db: AsyncSession, user_id: int) -> dict:
    """概览数字,给列表页显示用。"""
    entities = await db.scalar(
        select(func.count(KnowledgeEntity.id)).where(KnowledgeEntity.user_id == user_id)
    )
    relations = await db.scalar(
        select(func.count(KnowledgeRelation.id)).where(KnowledgeRelation.user_id == user_id)
    )
    documents = await db.scalar(
        select(func.count(func.distinct(KnowledgeEntityDocument.document_id))).where(
            KnowledgeEntityDocument.user_id == user_id
        )
    )
    return {
        "entities": int(entities or 0),
        "relations": int(relations or 0),
        "documents": int(documents or 0),
    }
