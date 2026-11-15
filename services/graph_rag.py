from sqlalchemy.ext.asyncio import AsyncSession

from crud.knowledge_graph import (
    find_entities_by_names,
    get_entity_relations,
)
from services.graph_extractor import extract_graph_from_chunk


async def retrieve_graph_context(
    db: AsyncSession,
    user_id: int,
    question: str,
    max_relations: int = 20
) -> str:
    """根据问题提取实体并查询一跳关系，生成给大模型的上下文。"""
    extracted = await extract_graph_from_chunk(question)
    names = [
        item.get("name", "")
        for item in extracted.get("entities", [])
        if isinstance(item, dict)
    ]

    entities = await find_entities_by_names(db, user_id, names)
    if not entities:
        return ""

    relations = await get_entity_relations(
        db,
        user_id,
        [entity.id for entity in entities],
        limit=max_relations
    )
    if not relations:
        return ""

    lines = ["图谱关系参考(来自用户资料,仅作线索,回答前请以原文为依据):"]
    for entity in entities[:5]:
        if entity.description:
            lines.append(f"- {entity.name}:{entity.description}")
    for relation in relations:
        lines.append(
            f"- {relation['source']} "
            f"—{relation['relation_type']}→ "
            f"{relation['target']}"
        )

    return "\n".join(lines)
