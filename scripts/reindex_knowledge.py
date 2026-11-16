"""重建已有知识库资料的切分、向量和图谱。

升级到"结构感知切分"后,老资料的文本块还是 500 字定长、没有章节信息,
需要跑一次这个脚本才能享受新的检索和引用效果。

用法(项目根目录):

    .\\.venv311\\Scripts\\python.exe scripts\\reindex_knowledge.py --all --dry-run
    .\\.venv311\\Scripts\\python.exe scripts\\reindex_knowledge.py --documents 3,7
    .\\.venv311\\Scripts\\python.exe scripts\\reindex_knowledge.py --all --graph

``--graph`` 会用云端模型重抽实体关系,资料多时比较慢,建议先不带它跑一遍。
"""
from __future__ import annotations

import argparse
import asyncio
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
if str(ROOT) not in sys.path:
    sys.path.insert(0, str(ROOT))

from sqlalchemy import delete, select  # noqa: E402

from config.database import AsyncSessionLocal  # noqa: E402
from models.knowledge import KnowledgeChunk, KnowledgeDocument  # noqa: E402
from models.knowledge_graph import (  # noqa: E402
    KnowledgeEntityDocument,
    KnowledgeRelation,
)
from services.cache import invalidate_user_rag_cache  # noqa: E402
from services.knowledge_revision import bump_revision,lock_owner
from services.chunking import chunk_blocks  # noqa: E402
from services.embedding import embed_texts  # noqa: E402
from services.knowledge_processor import (  # noqa: E402
    EMBED_BATCH,
    _extract_graph,
    extract_document_blocks,
)
from services.vector_store import add_chunks, delete_document_vectors  # noqa: E402


async def rebuild_document(
    db,
    document: KnowledgeDocument,
    with_graph: bool,
    dry_run: bool,
) -> dict:
    blocks = await extract_document_blocks(document)
    chunks = chunk_blocks(blocks, doc_title=document.filename)
    stats = {
        "document_id": document.id,
        "filename": document.filename,
        "blocks": len(blocks),
        "chunks": len(chunks),
    }
    if dry_run or not chunks:
        return stats
    await lock_owner(db,document.user_id)

    # 1. 清掉旧的向量、文本块、关系与实体出处
    await asyncio.to_thread(delete_document_vectors, document.id)
    await db.execute(
        delete(KnowledgeEntityDocument).where(
            KnowledgeEntityDocument.document_id == document.id
        )
    )
    await db.execute(
        delete(KnowledgeRelation).where(KnowledgeRelation.document_id == document.id)
    )
    await db.execute(
        delete(KnowledgeChunk).where(KnowledgeChunk.document_id == document.id)
    )
    await db.flush()

    # 2. 写入新文本块(带章节、页码、偏移)
    chunk_objects = []
    for index, chunk in enumerate(chunks):
        chunk_obj = KnowledgeChunk(
            document_id=document.id,
            content=chunk.text,
            chunk_index=index,
            heading_path=chunk.heading_path[:255] if chunk.heading_path else None,
            page_no=chunk.page_no,
            token_count=chunk.token_count,
            char_start=chunk.char_start,
            char_end=chunk.char_end,
        )
        db.add(chunk_obj)
        chunk_objects.append(chunk_obj)
    await db.flush()

    # 3. 重新算向量:用带上下文的文本,库里存原文
    for start in range(0, len(chunks), EMBED_BATCH):
        batch_chunks = chunks[start:start + EMBED_BATCH]
        batch_objects = chunk_objects[start:start + EMBED_BATCH]
        embeddings = await asyncio.to_thread(
            embed_texts, [chunk.embed_text for chunk in batch_chunks]
        )
        await asyncio.to_thread(
            add_chunks,
            document.user_id,
            document.id,
            [obj.id for obj in batch_objects],
            [chunk.text for chunk in batch_chunks],
            embeddings,
        )

    # 4. 可选:重抽图谱
    if with_graph:
        from types import SimpleNamespace

        entity_count, relation_count = await _extract_graph(
            db=db,
            task=SimpleNamespace(user_id=document.user_id, id=0),
            document=document,
            chunk_objects=chunk_objects,
        )
        stats["entities"] = entity_count
        stats["relations"] = relation_count

    await bump_revision(db,document.user_id)
    await db.commit()
    await invalidate_user_rag_cache(document.user_id)
    return stats


async def main() -> int:
    parser = argparse.ArgumentParser(description="重建知识库切分/向量/图谱")
    group = parser.add_mutually_exclusive_group(required=True)
    group.add_argument("--all", action="store_true", help="处理所有资料")
    group.add_argument("--documents", help="逗号分隔的 document id")
    parser.add_argument("--graph", action="store_true", help="同时重抽图谱(慢)")
    parser.add_argument("--dry-run", action="store_true", help="只统计,不写库")
    args = parser.parse_args()

    async with AsyncSessionLocal() as db:
        stmt = select(KnowledgeDocument)
        if args.documents:
            ids = [int(item) for item in args.documents.split(",") if item.strip().isdigit()]
            if not ids:
                print("没有解析到有效的 document id")
                return 2
            stmt = stmt.where(KnowledgeDocument.id.in_(ids))
        documents = list((await db.execute(stmt)).scalars().all())

        if not documents:
            print("没有找到资料")
            return 1

        print(f"共 {len(documents)} 份资料,开始重建…")
        total_chunks = 0
        failed = 0
        for document in documents:
            try:
                stats = await rebuild_document(db, document, args.graph, args.dry_run)
                total_chunks += stats["chunks"]
                print(
                    f"[{stats['document_id']}] {stats['filename']}: "
                    f"{stats['blocks']} 块 -> {stats['chunks']} 个文本块"
                    + (f", 实体 {stats.get('entities', 0)}" if stats.get("entities") else "")
                )
            except Exception as error:  # noqa: BLE001 - 单篇失败继续
                failed += 1
                print(f"[{document.id}] {document.filename} 失败: {error}")

        print(
            f"完成:{len(documents) - failed} 份成功,{failed} 份失败,"
            f"共 {total_chunks} 个文本块" + ("(dry-run 未写库)" if args.dry_run else "")
        )
        return 0 if failed == 0 else 3


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
