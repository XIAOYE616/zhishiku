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
CHECKPOINT_ROOT = Path(__file__).resolve().parents[1] / 'uploads/.task-checkpoints'


async def process_knowledge_document(task_id: int):
    from dataclasses import asdict
    import json, hashlib
    from contextlib import suppress
    from services.task_runtime import claim, LeaseLost
    lease = await claim(KnowledgeTask, task_id, sessions=AsyncSessionLocal)
    if lease is None: return {"status":"already_claimed"}
    heartbeat = asyncio.create_task(lease.heartbeat())
    try:
        async with AsyncSessionLocal() as db:
            document = await db.get(KnowledgeDocument, lease.document_id)
            if not document or document.user_id != lease.user_id:
                raise ValueError("资料不存在或归属不匹配")
            if not Path(document.file_path).is_file(): raise ValueError("原文件不存在，请重新上传")
            filename, owner = document.filename, document.user_id
            signature = "bge-token-v2:" + (document.content_hash or hashlib.sha256(Path(document.file_path).read_bytes()).hexdigest())
            checkpoint = dict(lease.checkpoint) if lease.checkpoint.get('signature') == signature else {'signature':signature}
            cache = CHECKPOINT_ROOT / str(task_id)
            cache.mkdir(parents=True,exist_ok=True)
            parsed = cache / 'blocks.json'
            if checkpoint.get('parsed') and parsed.is_file():
                blocks = [Block(**entry) for entry in json.loads(parsed.read_text(encoding='utf-8'))]
            else:
                await lease.progress('parsing',10)
                blocks = await extract_document_blocks(document, parse_cache_dir=cache / "pages")
                if not any(block.text.strip() for block in blocks): raise ValueError('文件中没有可用文本')
                temporary = cache / (lease.token+'.tmp')
                temporary.write_text(json.dumps([asdict(block) for block in blocks],ensure_ascii=False),encoding='utf-8')
                await lease.lock(db)
                temporary.replace(parsed)
                await db.commit()
                checkpoint['parsed']=True
                await lease.progress('parsing',25,checkpoint)
            chunks=chunk_blocks(blocks,doc_title=filename)
            if not chunks: raise ValueError('文件切分后没有可用文本')
            rows=(await db.scalars(select(KnowledgeChunk).where(KnowledgeChunk.document_id==lease.document_id).order_by(KnowledgeChunk.chunk_index))).all()
            if not checkpoint.get('chunks_ready') or len(rows)!=len(chunks):
                await lease.lock(db)
                for model in (KnowledgeRelation,KnowledgeEntityDocument,KnowledgeChunk):
                    await db.execute(delete(model).where(model.document_id==lease.document_id))
                await asyncio.to_thread(delete_document_vectors,lease.document_id)
                rows=[]
                for index,chunk in enumerate(chunks):
                    row=KnowledgeChunk(document_id=lease.document_id,content=chunk.text,chunk_index=index,
                        heading_path=chunk.heading_path[:255] or None,page_no=chunk.page_no,token_count=chunk.token_count,
                        char_start=chunk.char_start,char_end=chunk.char_end)
                    db.add(row);rows.append(row)
                await db.commit()
                checkpoint.update(chunks_ready=True,embedded=0)
                await lease.progress('embedding',35,checkpoint)
            start_at=int(checkpoint.get('embedded',0))
            for start in range(start_at,len(chunks),EMBED_BATCH):
                batch=chunks[start:start+EMBED_BATCH];batch_rows=rows[start:start+EMBED_BATCH]
                vectors=await asyncio.to_thread(embed_texts,[chunk.embed_text for chunk in batch])
                await lease.lock(db)
                await asyncio.to_thread(add_chunks,owner,lease.document_id,[row.id for row in batch_rows],
                    [chunk.text for chunk in batch],vectors)
                await db.commit()
                checkpoint['embedded']=start+len(batch)
                await lease.progress('embedding',35+int(60*checkpoint['embedded']/len(chunks)),checkpoint)
            await invalidate_user_rag_cache(owner)
            await lease.progress('completed',100,checkpoint,status='completed')
            return {'status':'completed','chunks':len(chunks),'graph':'not_requested'}
    except LeaseLost:
        return {'status':'superseded'}
    except Exception as error:
        logger.exception('knowledge task failed task=%s',task_id)
        with suppress(LeaseLost):
            safe_input=isinstance(error,ValueError) and str(error).startswith(('PDF','文件','原文件','资料','需OCR','暂不支持'))
            message=str(error)[:180] if safe_input else f'资料处理失败，原文件和检查点已保留；请查看任务 {task_id} 的后台日志'
            await lease.progress('failed',0,status='failed',error=message)
        return {'status':'failed'}
    finally:
        heartbeat.cancel()
        with suppress(asyncio.CancelledError): await heartbeat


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


async def extract_document_blocks(document, *, parse_cache_dir=None) -> list[Block]:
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
        return await asyncio.to_thread(blocks_from_pdf, content, parse_cache_dir)

    if file_type == "docx":
        return await asyncio.to_thread(blocks_from_docx, content)

    if file_type in {"wav", "mp3", "m4a", "flac", "ogg"}:
        text = await asyncio.to_thread(transcribe_audio, file_path)
        return blocks_from_text(text)

    raise RuntimeError(f"不支持的文件类型：{file_type}")


def _decode_text(content: bytes) -> str:
    for encoding in ("utf-8-sig", "utf-8", "gb18030"):
        try:
            return content.decode(encoding)
        except UnicodeDecodeError:
            continue
    return content.decode("utf-8", errors="replace")


async def extract_document_text(document) -> str:
    """兼容旧调用:把结构块拼回纯文本。"""
    blocks = await extract_document_blocks(document)
    return "\n".join(block.text for block in blocks if block.text.strip())
