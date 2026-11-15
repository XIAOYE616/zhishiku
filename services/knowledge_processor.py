from pathlib import Path

import asyncio
import os
import logging

from sqlalchemy import select, update, delete

from config.database import AsyncSessionLocal
from crud.knowledge_task import update_task_status
from models.knowledge import KnowledgeDocument
from models.knowledge_task import KnowledgeTask

from services.ocr import extract_text_from_image
from models.knowledge import KnowledgeChunk
from models.knowledge_graph import KnowledgeRelation, KnowledgeEntityDocument
from services.chunking import chunk_blocks
from services.document_structure import (
    Block,
    blocks_from_docx,
    blocks_from_pdf,
    blocks_from_text,
)
from services.embedding import embed_texts
from services.vector_store import add_chunks, delete_document_vectors
from crud.knowledge_graph import save_chunk_graph
from services.graph_extractor import extract_graph_from_chunk
from services.cache import invalidate_user_rag_cache
from services.audio_transcription import transcribe_audio

# 图谱抽取并发度:云端模型可以并行,但不能把对端打满
GRAPH_CONCURRENCY = int(os.getenv("GRAPH_EXTRACT_CONCURRENCY", "3"))
EMBED_BATCH = 32
logger = logging.getLogger(__name__)


async def process_knowledge_document(task_id: int):
    # 后台任务必须自己创建数据库会话
    async with AsyncSessionLocal() as db:
        task_stmt = select(KnowledgeTask).where(
            KnowledgeTask.id == task_id
        )

        task_result = await db.execute(task_stmt)
        task = task_result.scalar_one_or_none()

        if task is None:
            return

        # Celery redelivery must not rerun completed/processing/failed work.
        claimed = await db.execute(update(KnowledgeTask).where(KnowledgeTask.id == task_id,
            KnowledgeTask.status == "queued").values(status="processing", stage="parsing", progress=10))
        if claimed.rowcount != 1:
            await db.rollback()
            return
        await db.commit()
        await db.refresh(task)
        document_id, user_id = task.document_id, task.user_id

        try:
            await update_task_status(
                db=db,
                task_id=task.id,
                status="processing",
                stage="parsing",
                progress=10
            )

            document_stmt = select(KnowledgeDocument).where(
                KnowledgeDocument.id == task.document_id
            )

            document_result = await db.execute(document_stmt)
            document = document_result.scalar_one_or_none()

            if document is None:
                raise RuntimeError("知识库文件不存在")
            if document.user_id != user_id:
                raise RuntimeError("知识库任务归属异常")

            # A previous failed attempt may have committed some batches. Never
            # append duplicate chunks/relations when the owner requests retry.
            for model in (KnowledgeRelation, KnowledgeEntityDocument, KnowledgeChunk):
                await db.execute(delete(model).where(model.document_id == document_id))
            await db.commit()
            await asyncio.to_thread(delete_document_vectors, document_id)

            file_path = Path(document.file_path)

            if not file_path.exists():
                raise RuntimeError("原文件不存在")

            # 1. 读取并解析成结构块(标题/段落/表格/页码)
            blocks = await extract_document_blocks(document)

            if not any(block.text.strip() for block in blocks):
                raise RuntimeError("文件中没有可用文本")

            await update_task_status(
                db=db,
                task_id=task.id,
                status="processing",
                stage="parsing",
                progress=25
            )

            # 2. 结构感知切分
            chunks = chunk_blocks(blocks, doc_title=document.filename)

            if not chunks:
                raise RuntimeError("文件切分后没有可用文本")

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

            # 3. Embedding:用带「文档名 › 章节」前缀的文本算向量,
            #    但向量库里存的仍是原文,引用时不会把前缀显示出来。
            await update_task_status(
                db=db,
                task_id=task.id,
                status="processing",
                stage="embedding",
                progress=40
            )

            for start in range(0, len(chunks), EMBED_BATCH):
                batch_chunks = chunks[start:start + EMBED_BATCH]
                batch_objects = chunk_objects[start:start + EMBED_BATCH]
                batch_ids = [chunk.id for chunk in batch_objects]

                embeddings = await asyncio.to_thread(
                    embed_texts,
                    [chunk.embed_text for chunk in batch_chunks]
                )

                await asyncio.to_thread(
                    add_chunks,
                    task.user_id,
                    document.id,
                    batch_ids,
                    [chunk.text for chunk in batch_chunks],
                    embeddings
                )

                finished = start + len(batch_chunks)
                progress = 40 + int(
                    finished / len(chunks) * 30
                )

                await update_task_status(
                    db=db,
                    task_id=task.id,
                    status="processing",
                    stage="embedding",
                    progress=min(progress, 70)
                )

            await update_task_status(
                db=db,
                task_id=task.id,
                status="processing",
                stage="graph",
                progress=70
            )

            # 4. 图谱抽取:全部文本块,并发调用、顺序落库
            graph_entity_count, graph_relation_count = await _extract_graph(
                db=db,
                task=task,
                document=document,
                chunk_objects=chunk_objects,
            )

            await invalidate_user_rag_cache(task.user_id)

            await update_task_status(
                db=db,
                task_id=task.id,
                status="completed",
                stage="completed",
                progress=100
            )

            print(
                f"知识库处理完成: document={document.id} chunks={len(chunk_objects)} "
                f"entities={graph_entity_count} relations={graph_relation_count}"
            )

        except Exception as error:
            logger.exception("知识库处理失败 task=%s document=%s", task_id, document_id)
            # flush/commit errors poison the SQLAlchemy transaction. Clear it
            # before recording a visible terminal state in a fresh transaction.
            await db.rollback()
            await update_task_status(
                db=db,
                task_id=task_id,
                status="failed",
                stage="failed",
                progress=0,
                error_message="资料处理失败，原文件已保留；请检查后台日志后重新上传同一文件以重试"
            )


async def _extract_graph(db, task, document, chunk_objects) -> tuple[int, int]:
    """并发抽取,按完成顺序串行保存,避免同一个会话被并发使用。"""
    if not chunk_objects:
        return 0, 0

    task_id = getattr(task, "id", 0) or 0
    semaphore = asyncio.Semaphore(max(1, GRAPH_CONCURRENCY))

    async def one(chunk_obj):
        async with semaphore:
            try:
                return chunk_obj, await extract_graph_from_chunk(chunk_obj.content)
            except Exception as error:
                print(f"文本块 {chunk_obj.id} 图谱提取失败:{error}")
                return chunk_obj, None

    entity_count = 0
    relation_count = 0
    total = len(chunk_objects)
    done = 0

    tasks = [asyncio.create_task(one(chunk_obj)) for chunk_obj in chunk_objects]
    try:
        for finished in asyncio.as_completed(tasks):
            chunk_obj, graph = await finished
            done += 1
            if graph:
                try:
                    async with db.begin_nested():
                        result = await save_chunk_graph(
                            db=db,
                            user_id=task.user_id,
                            document_id=document.id,
                            chunk_id=chunk_obj.id,
                            graph=graph,
                        )
                        await db.flush()
                    entity_count += result["entity_count"]
                    relation_count += result["relation_count"]
                except Exception as error:
                    print(f"文本块 {chunk_obj.id} 图谱保存失败:{error}")

            progress = 70 + int(done / total * 25)
            if task_id:
                await update_task_status(
                    db=db,
                    task_id=task_id,
                    status="processing",
                    stage="graph",
                    progress=min(progress, 95),
                )
    finally:
        for pending in tasks:
            if not pending.done():
                pending.cancel()
        await asyncio.gather(*tasks, return_exceptions=True)

    return entity_count, relation_count


async def extract_document_blocks(document) -> list[Block]:
    """按文件类型解析成结构块。"""
    file_path = Path(document.file_path)
    content = await asyncio.to_thread(file_path.read_bytes)
    file_type = document.file_type

    if file_type == "txt":
        return blocks_from_text(_decode_text(content))

    if file_type in {"png", "jpg", "jpeg"}:
        text = await asyncio.to_thread(extract_text_from_image, content)
        return blocks_from_text(text)

    if file_type == "pdf":
        return await asyncio.to_thread(blocks_from_pdf, content)

    if file_type == "docx":
        return await asyncio.to_thread(blocks_from_docx, content)

    if file_type in {"wav", "mp3", "m4a", "flac", "ogg"}:
        text = await asyncio.to_thread(transcribe_audio, file_path)
        return blocks_from_text(text)

    raise RuntimeError(f"不支持的文件类型：{file_type}")


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8", "utf-8-sig", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


async def extract_document_text(document) -> str:
    """兼容旧调用:把结构块拼回纯文本。"""
    blocks = await extract_document_blocks(document)
    return "\n".join(block.text for block in blocks if block.text.strip())
