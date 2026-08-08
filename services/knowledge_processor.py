from pathlib import Path

from sqlalchemy import select

from config.database import AsyncSessionLocal
from crud.knowledge_task import update_task_status
from models.knowledge import KnowledgeDocument
from models.knowledge_task import KnowledgeTask
import asyncio

from services.ocr import extract_text_from_image
from services.document_parser import (
    extract_text_from_docx,
    extract_text_from_pdf,
)
from models.knowledge import KnowledgeChunk
from utils.text_splitter import split_text
from services.embedding import embed_texts
from services.vector_store import add_chunks
from crud.knowledge_graph import save_chunk_graph
from services.graph_extractor import extract_graph_from_chunk
from services.cache import invalidate_user_rag_cache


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

            file_path = Path(document.file_path)

            if not file_path.exists():
                raise RuntimeError("原文件不存在")


            # 1. 读取文件
            text = await extract_document_text(document)

            if not text.strip():
                raise RuntimeError("文件中没有可用文本")

            await update_task_status(
                db=db,
                task_id=task.id,
                status="processing",
                stage="parsing",
                progress=25
            )
            # 2. OCR / PDF / DOCX 解析 # 3. 文本切分
            chunks = split_text(text)

            if not chunks:
                raise RuntimeError("文件切分后没有可用文本")
            chunk_objects = []

            for index, chunk in enumerate(chunks):
                chunk_obj = KnowledgeChunk(
                    document_id=document.id,
                    content=chunk,
                    chunk_index=index
                )

                db.add(chunk_obj)
                chunk_objects.append(chunk_obj)

            await db.flush()

            # 4. Embedding
            await update_task_status(
                db=db,
                task_id=task.id,
                status="processing",
                stage="embedding",
                progress=40
            )

            batch_size = 32

            for start in range(0, len(chunks), batch_size):
                batch_chunks = chunks[start:start + batch_size]
                batch_objects = chunk_objects[start:start + batch_size]
                batch_ids = [chunk.id for chunk in batch_objects]

                embeddings = await asyncio.to_thread(
                    embed_texts,
                    batch_chunks
                )

                await asyncio.to_thread(
                    add_chunks,
                    task.user_id,
                    document.id,
                    batch_ids,
                    batch_chunks,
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

            graph_entity_count = 0
            graph_relation_count = 0

            # Limit the first version to 20 chunks to control model cost and latency.
            for chunk_obj in chunk_objects[:20]:
                try:
                    graph = await extract_graph_from_chunk(
                        chunk_obj.content
                    )

                    graph_result = await save_chunk_graph(
                        db=db,
                        user_id=task.user_id,
                        document_id=document.id,
                        chunk_id=chunk_obj.id,
                        graph=graph
                    )

                    graph_entity_count += graph_result["entity_count"]
                    graph_relation_count += graph_result["relation_count"]

                except Exception as error:
                    print(
                        f"文本块 {chunk_obj.id} 图谱提取失败：{error}"
                    )

            await invalidate_user_rag_cache(task.user_id)

            await update_task_status(
                db=db,
                task_id=task.id,
                status="completed",
                stage="completed",
                progress=100
            )

            # 5. Graph RAG
            # 6. 保存 ChromaDB 和 MySQL

        except Exception as error:
            await update_task_status(
                db=db,
                task_id=task.id,
                status="failed",
                stage=task.stage,
                progress=task.progress,
                error_message=str(error)
            )

async def extract_document_text(document) -> str:
    file_path = Path(document.file_path)

    content = await asyncio.to_thread(
        file_path.read_bytes
    )

    if document.file_type == "txt":
        return content.decode("utf-8")

    if document.file_type in {"png", "jpg", "jpeg"}:
        return await asyncio.to_thread(
            extract_text_from_image,
            content
        )

    if document.file_type == "pdf":
        return await asyncio.to_thread(
            extract_text_from_pdf,
            content
        )

    if document.file_type == "docx":
        return await asyncio.to_thread(
            extract_text_from_docx,
            content
        )

    raise RuntimeError(
        f"不支持的文件类型：{document.file_type}"
    )
