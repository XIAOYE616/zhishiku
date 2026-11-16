from datetime import datetime, timedelta
from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    Form,
    HTTPException,
    UploadFile,
)
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from models.knowledge import KnowledgeChunk, KnowledgeDocument
from models.knowledge import DocumentTag
from models.knowledge_graph import KnowledgeRelation, KnowledgeEntityDocument
from models.knowledge_task import KnowledgeTask
from models.pdf_conversion_task import PdfConversionTask
from starlette.concurrency import run_in_threadpool

from services.vector_store import add_chunks, delete_document_vectors
from services.cache import invalidate_user_rag_cache
from services.knowledge_revision import bump_revision
from fastapi.responses import FileResponse
from fastapi import Query
from crud.knowledge_search import search_chunks_by_keyword
from crud.knowledge_library import tags_for_documents
from crud.knowledge_task import create_task, get_task_by_id
from crud.pdf_conversion_task import (
    cleanup_expired_pdf_conversion_tasks,
    get_pdf_conversion_task,
)
from services.pdf_to_word import (
    PDF_TO_WORD_RESULT_DIR,
    PDF_TO_WORD_SOURCE_DIR,
    ensure_pdf_to_word_directories,
    inspect_conversion_upload,
    is_managed_conversion_file,
    remove_managed_conversion_file,
    PdfConversionError,
)
from worker.tasks import process_knowledge_task, process_pdf_to_word_task_job
import hashlib
import asyncio
import os
import logging
from services.upload_validation import read_upload, upload_basename

logger = logging.getLogger(__name__)


def remove_upload_file(path):
    path = Path(path).resolve()
    if UPLOAD_DIR.resolve() in path.parents:
        try:
            path.unlink(missing_ok=True)
        except OSError:
            logger.exception("清理上传文件失败")


async def clear_document_projection(db, document_id):
    for model in (KnowledgeRelation, KnowledgeEntityDocument, KnowledgeChunk):
        await db.execute(delete(model).where(model.document_id == document_id))


async def enqueue_document(db, task):
    from datetime import datetime
    task.dispatched_at = datetime.now()
    await db.commit()
    try:
        await asyncio.to_thread(process_knowledge_task.apply_async, args=[task.id], retry=False)
        return True
    except Exception:
        logger.exception("知识库队列投递失败 task=%s", task.id)
        await db.execute(update(KnowledgeTask).where(KnowledgeTask.id == task.id, KnowledgeTask.status == "queued").values(
            status="queued", stage="queued", progress=0,
            error_message="后台队列暂不可用，文件已保留；恢复服务后请点击重试或重新上传同一文件"))
        await db.commit()
        await db.refresh(task)
        return True  # Persisted intent is replayed when the broker recovers.

router = APIRouter(
    prefix="/api/knowledge",
    tags=["knowledge"]
)


UPLOAD_DIR = Path("uploads")
SUPPORTED_FILE_TYPES = {
    "txt",
    "png",
    "jpg",
    "jpeg",
    "pdf",
    "docx",
    "wav",
    "mp3",
    "m4a",
    "flac",
    "ogg",
}
MAX_UPLOAD_SIZE = int(os.getenv('KNOWLEDGE_MAX_UPLOAD_MB', '50')) * 1024 * 1024
AUDIO_MAX_UPLOAD_SIZE = 100 * 1024 * 1024
PDF_TO_WORD_RETENTION = timedelta(hours=24)


@router.get("/documents")
async def list_documents(
    collection_id: int | None = Query(default=None, ge=1),
    tag: str | None = Query(default=None, max_length=40),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    stmt = (
        select(
            KnowledgeDocument,
            func.count(KnowledgeChunk.id).label("chunk_count")
        )
        .outerjoin(
            KnowledgeChunk,
            KnowledgeChunk.document_id == KnowledgeDocument.id
        )
        .where(KnowledgeDocument.user_id == current_user.userid)
        .group_by(KnowledgeDocument.id)
        .order_by(KnowledgeDocument.created_at.desc())
    )

    if collection_id is not None:
        stmt = stmt.where(KnowledgeDocument.collection_id == collection_id)

    if tag:
        tagged_ids = select(DocumentTag.document_id).where(DocumentTag.tag == tag)
        stmt = stmt.where(KnowledgeDocument.id.in_(tagged_ids))

    result = await db.execute(stmt)
    rows = result.all()
    latest_tasks = {}
    document_ids = [document.id for document, _ in rows]

    tag_map = await tags_for_documents(db, document_ids)
    if document_ids:
        tasks = await db.scalars(select(KnowledgeTask).where(
            KnowledgeTask.user_id == current_user.userid,
            KnowledgeTask.document_id.in_(document_ids)
        ).order_by(KnowledgeTask.id.desc()))
        for task in tasks:
            if task.document_id not in latest_tasks:
                latest_tasks[task.document_id] = {
                    "task_id": task.id, "status": task.status, "stage": task.stage,
                    "progress": task.progress, "error_message": task.error_message,
                }

    return {
        "data": [
            {
                "id": document.id,
                "filename": document.filename,
                "file_type": document.file_type,
                "content_hash": document.content_hash,
                "chunk_count": chunk_count,
                "collection_id": document.collection_id,
                "source_kind": document.source_kind or "file",
                "tags": tag_map.get(document.id, []),
                "latest_task": latest_tasks.get(document.id),
                "created_at": document.created_at.isoformat()
            }
            for document, chunk_count in rows
        ]
    }

def _pdf_to_word_response(task: PdfConversionTask) -> dict:
    result_path = Path(task.result_path) if task.result_path else None
    download_available = bool(
        task.status == "completed"
        and task.expires_at is not None
        and task.expires_at > datetime.now()
        and result_path is not None
        and is_managed_conversion_file(result_path)
        and result_path.exists()
    )
    return {
        "task_id": task.id,
        "filename": task.filename,
        "status": task.status,
        "stage": task.stage,
        "progress": task.progress,
        "input_type": task.input_type,
        "conversion_mode": task.conversion_mode,
        "quality_level": task.quality_level,
        "quality_notes": task.quality_notes,
        "page_count": task.page_count,
        "duration_ms": task.duration_ms,
        "used_device": task.used_device,
        "error_message": task.error_message,
        "download_available": download_available,
        "expires_at": task.expires_at.isoformat() if task.expires_at else None,
        "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat(),
    }


@router.post("/pdf-to-word")
async def create_pdf_to_word_task(
    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await cleanup_expired_pdf_conversion_tasks(db)
    filename = upload_basename(file.filename)
    suffix = Path(filename).suffix.lower()
    if suffix not in {".pdf", ".jpg", ".jpeg", ".png"}:
        raise HTTPException(status_code=400, detail="仅支持 PDF、JPG、JPEG、PNG 文件转为 Word")

    from services.pdf_to_word import DOCUMENT_CONVERTER_MAX_FILE_SIZE
    content = await read_upload(file, DOCUMENT_CONVERTER_MAX_FILE_SIZE, detail="转换文件超过大小限制")
    try:
        inspection = await asyncio.to_thread(inspect_conversion_upload, filename, content)
    except PdfConversionError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    ensure_pdf_to_word_directories()
    conversion_id = uuid4().hex
    source_path = PDF_TO_WORD_SOURCE_DIR / f"{conversion_id}{suffix}"
    result_path = PDF_TO_WORD_RESULT_DIR / f"{conversion_id}.docx"
    source_path.write_bytes(content)
    task = PdfConversionTask(
        user_id=current_user.userid,
        filename=filename,
        source_path=str(source_path),
        result_path=str(result_path),
        input_type=inspection.input_type,
        page_count=inspection.page_count,
        used_device="等待本地识别设备分配",
    )
    db.add(task)
    try:
        await db.commit()
        await db.refresh(task)
    except Exception:
        remove_managed_conversion_file(source_path)
        raise

    try:
        await asyncio.to_thread(process_pdf_to_word_task_job.apply_async, args=[task.id], retry=False)
    except Exception:
        task.status = "failed"
        task.stage = "failed"
        task.progress = 100
        task.error_message = "高保真转 Word 服务暂不可用，请稍后重试"
        task.expires_at = datetime.now() + PDF_TO_WORD_RETENTION
        remove_managed_conversion_file(source_path)
        await db.commit()
    return _pdf_to_word_response(task)


@router.get("/pdf-to-word/tasks/{task_id}")
async def get_pdf_to_word_task(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await cleanup_expired_pdf_conversion_tasks(db)
    task = await get_pdf_conversion_task(db, task_id, current_user.userid)
    if task is None:
        raise HTTPException(status_code=404, detail="转换任务不存在或已过期")
    return _pdf_to_word_response(task)


@router.get("/pdf-to-word/tasks/{task_id}/download")
async def download_pdf_to_word_result(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    await cleanup_expired_pdf_conversion_tasks(db)
    task = await get_pdf_conversion_task(db, task_id, current_user.userid)
    if task is None:
        raise HTTPException(status_code=404, detail="转换任务不存在或已过期")
    if task.status != "completed" or not task.result_path:
        raise HTTPException(status_code=409, detail="转换尚未完成，暂时无法下载")
    result_path = Path(task.result_path)
    if not is_managed_conversion_file(result_path) or not result_path.exists():
        raise HTTPException(status_code=404, detail="转换结果已不存在或已过期")
    return FileResponse(
        path=result_path,
        media_type="application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        filename=f"{Path(task.filename).stem or 'converted'}.docx",
        content_disposition_type="attachment",
    )


#上传文件
@router.post("/upload")
async def upload_document(

    file: UploadFile = File(...),
    filename: str | None = Form(default=None, max_length=255),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    # Mini-program temporary paths do not reliably retain the selected filename.
    # Accept an optional basename while keeping browser uploads compatible.
    file.filename = upload_basename(filename if filename is not None else file.filename)
    # 统一取出 然后 全小写 + 去掉点 得到扩展名，方便校验文件类型
    file_type = Path(file.filename).suffix.lower().lstrip(".")

    if file_type not in SUPPORTED_FILE_TYPES:
        raise HTTPException(
            status_code=400,
            detail=(
                "目前支持 TXT、PNG、JPG、JPEG、PDF、DOCX、"
                "WAV、MP3、M4A、FLAC、OGG 文件"
            )
        )

    max_upload_size = AUDIO_MAX_UPLOAD_SIZE if file_type in {
        "wav", "mp3", "m4a", "flac", "ogg"
    } else MAX_UPLOAD_SIZE
    content = await read_upload(file, max_upload_size, detail="音频文件不能超过 100MB" if max_upload_size == AUDIO_MAX_UPLOAD_SIZE else f"文件不能超过 {MAX_UPLOAD_SIZE//1024//1024}MB")

    content_hash = hashlib.sha256(content).hexdigest()
    # Cross-process serialization: concurrent uploads by one owner must not
    # both pass the duplicate/same-name checks before either commits.
    await db.scalar(select(User).where(User.userid == current_user.userid).with_for_update())

    # 相同用户上传相同内容时直接复用已有文档。
    same_document_stmt = select(KnowledgeDocument).where(
        KnowledgeDocument.user_id == current_user.userid,
        KnowledgeDocument.content_hash == content_hash
    ).with_for_update().execution_options(populate_existing=True)
    same_document_result = await db.execute(same_document_stmt)
    same_document = same_document_result.scalars().first()

    if same_document is not None:
        latest = await db.scalar(select(KnowledgeTask).where(KnowledgeTask.document_id == same_document.id,
            KnowledgeTask.user_id == current_user.userid).order_by(KnowledgeTask.id.desc()).limit(1).with_for_update())
        if latest and latest.status == "failed":
            task = await create_task(db, current_user.userid, same_document.id, commit=False)
            await db.commit()
            queued = await enqueue_document(db, task)
            return {"message": "文件已保留，已重新提交处理" if queued else task.error_message,
                    "document_id": same_document.id, "filename": same_document.filename,
                    "task_id": task.id, "status": "retrying" if queued else "failed", "content_hash": content_hash}
        return {
            "message": "文件内容已存在，无需重复上传",
            "document_id": same_document.id,
            "filename": same_document.filename,
            "status": "duplicate",
            "content_hash": content_hash,
        }

    # 同名但内容不同，视为更新；没有同名文件则创建新文档。
    old_document_stmt = select(KnowledgeDocument).where(
        KnowledgeDocument.user_id == current_user.userid,
        KnowledgeDocument.filename == file.filename
    ).with_for_update().execution_options(populate_existing=True)
    old_document_result = await db.execute(old_document_stmt)
    old_document = old_document_result.scalars().first()

    if old_document is not None:
        active_task_stmt = select(KnowledgeTask).where(
            KnowledgeTask.document_id == old_document.id,
            KnowledgeTask.status.in_(["queued", "processing"])
        ).with_for_update()
        active_task_result = await db.execute(active_task_stmt)
        active_task = active_task_result.scalars().first()

        if active_task is not None:
            raise HTTPException(
                status_code=409,
                detail="该文件正在处理中，请稍后再更新"
            )

    UPLOAD_DIR.mkdir(exist_ok=True)
    saved_name = f"{uuid4().hex}.{file_type}"
    file_path = UPLOAD_DIR / saved_name
    file_path.write_bytes(content)

    old_file_path = None

    if old_document is not None:
        old_file_path = Path(old_document.file_path)

        old_document.file_path = str(file_path)
        old_document.file_type = file_type
        old_document.content_hash = content_hash
        document = old_document
        status = "updated"
    else:
        document = KnowledgeDocument(
            user_id=current_user.userid,
            filename=file.filename,
            file_path=str(file_path),
            file_type=file_type,
            content_hash=content_hash
        )
        db.add(document)
        status = "created"

    try:
        if old_document is not None:
            await clear_document_projection(db, document.id)
        await db.flush()
        task = await create_task(db, current_user.userid, document.id, commit=False)
        await db.commit()
    except BaseException:
        await db.rollback()
        remove_upload_file(file_path)
        raise
    await invalidate_user_rag_cache(current_user.userid)

    queued = await enqueue_document(db, task)

    if old_file_path is not None:
        remove_upload_file(old_file_path)

    return {
        "message": (
            "文件更新成功，正在后台处理"
            if status == "updated"
            else "文件上传成功，正在后台处理"
        ) if queued else task.error_message,
        "document_id": document.id,
        "filename": document.filename,
        "task_id": task.id,
        "status": status if queued else "failed",
        "content_hash": content_hash,
    }

#导入聊天记录(本机文件 / 粘贴文本)
@router.post("/import/chat")
async def import_chat_records(
    file: UploadFile | None = File(default=None),
    text: str | None = Form(default=None, max_length=MAX_UPLOAD_SIZE),
    title: str | None = Form(default=None, max_length=160),
    source: str = Form(default="豆包", max_length=20),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """把豆包等聊天记录转成知识库资料。

    ``file`` 与 ``text`` 二选一:手机端从本机选文件,桌面端也可以直接粘贴。
    """
    from services.knowledge_import import dispatch_tasks, import_chat_documents

    source = (source or "豆包").strip()[:20] or "豆包"

    if file is not None and file.filename is not None:
        content = await read_upload(file, MAX_UPLOAD_SIZE, detail="聊天记录文件不能超过 10MB")
        filename = upload_basename(file.filename)
    elif text and text.strip():
        content = text.encode("utf-8")
        filename = "粘贴的聊天记录.txt"
    else:
        raise HTTPException(status_code=400, detail="请选择聊天记录文件,或粘贴对话文本")

    if not content:
        raise HTTPException(status_code=400, detail="内容为空")
    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(status_code=400, detail="聊天记录文件不能超过 10MB")

    try:
        result = await import_chat_documents(
            db=db,
            user_id=current_user.userid,
            content=content,
            filename=filename,
            source=source,
            title=title,
        )
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error

    task_ids = [
        item["task_id"]
        for item in result["documents"]
        if item.get("status") in {"created", "retrying"} and item.get("task_id")
    ]
    mode = await dispatch_tasks(task_ids)

    created = [item for item in result["documents"] if item.get("status") in {"created", "retrying"}]
    return {
        "message": "资料已保存，但部分任务未能排队；请恢复后台队列后重试" if mode == "partial_failure" else (
            f"已导入 {len(created)} 份聊天记录,正在后台处理"
            if created
            else "这些聊天记录已经在知识库里了"
        ),
        "status": "created" if created else "duplicate",
        "queued": mode,
        "documents": result["documents"],
        "conversations": result["conversations"],
        "turns": result["turns"],
        "source": result["source"],
    }


#查看知识库
@router.get("/documents/{document_id}/file")
async def get_document_file(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    stmt = select(KnowledgeDocument).where(
        KnowledgeDocument.id == document_id,
        KnowledgeDocument.user_id == current_user.userid
    )
    result = await db.execute(stmt)
    document = result.scalar_one_or_none()

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="文件不存在或无权访问"
        )

    file_path = Path(document.file_path).resolve()
    upload_dir = UPLOAD_DIR.resolve()

    # 防止数据库里的路径被篡改后读取项目外的文件
    if upload_dir not in file_path.parents or not file_path.exists():
        raise HTTPException(
            status_code=404,
            detail="原文件已不存在"
        )

    media_types = {
        "txt": "text/plain; charset=utf-8",
        "pdf": "application/pdf",
        "png": "image/png",
        "jpg": "image/jpeg",
        "jpeg": "image/jpeg",
        "docx": (
            "application/vnd.openxmlformats-officedocument."
            "wordprocessingml.document"
        ),
        "wav": "audio/wav",
        "mp3": "audio/mpeg",
        "m4a": "audio/mp4",
        "flac": "audio/flac",
        "ogg": "audio/ogg",
    }

    return FileResponse(
        path=file_path,
        media_type=media_types.get(document.file_type),
        filename=document.filename,
        content_disposition_type="inline"
    )

#删除知识库
@router.delete("/documents/{document_id}")
#找到 KnowledgeDocument
async def delete_document(
    document_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    await db.scalar(select(User).where(User.userid == current_user.userid).with_for_update())
    stmt = select(KnowledgeDocument).where(
        KnowledgeDocument.id == document_id,
        KnowledgeDocument.user_id == current_user.userid
    ).with_for_update()

    result = await db.execute(stmt)
    document = result.scalar_one_or_none()

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="文件不存在或无权删除"
        )
    active = await db.scalar(select(KnowledgeTask.id).where(KnowledgeTask.document_id == document.id,
        KnowledgeTask.status.in_(["queued", "processing"])).limit(1).with_for_update())
    if active:
        raise HTTPException(409, "该文件正在处理中，请完成后再删除")

    # Relations and tasks reference the document's chunks/document.
    from models.document_job import DocumentJob
    await db.execute(delete(DocumentJob).where(DocumentJob.document_id==document.id))
    await clear_document_projection(db, document.id)
    await db.execute(delete(DocumentTag).where(DocumentTag.document_id == document.id))
    await db.execute(
        delete(KnowledgeTask).where(
            KnowledgeTask.document_id == document.id
        )
    )
    file_path = Path(document.file_path)
    await db.delete(document)
    await bump_revision(db,current_user.userid)
    await db.commit()

    await invalidate_user_rag_cache(current_user.userid)

    try:
        await run_in_threadpool(delete_document_vectors, document_id)
    except Exception:
        # SQL ownership/chunk checks prevent stale vectors being returned.
        logger.exception("文档已删除，向量清理失败 document=%s", document_id)
    remove_upload_file(file_path)

    return {
        "message": "知识库文件删除成功",
        "document_id": document_id
    }


@router.get("/search")
async def search_knowledge(
    keyword: str = Query(
        min_length=1,
        max_length=100
    ),
    limit: int = Query(
        default=10,
        ge=1,
        le=20
    ),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    results = await search_chunks_by_keyword(
        db,
        current_user.userid,
        keyword,
        limit
    )

    return {
        "message": "关键词搜索成功",
        "data": results
    }

@router.get("/tasks/{task_id}")
async def get_knowledge_task_api(
    task_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    task = await get_task_by_id(
        db=db,
        task_id=task_id,
        user_id=current_user.userid
    )

    if task is None:
        raise HTTPException(
            status_code=404,
            detail="任务不存在或无权访问"
        )

    return {
        "task_id": task.id,
        "document_id": task.document_id,
        "status": task.status,
        "stage": task.stage,
        "progress": task.progress,
        "error_message": task.error_message,
        "created_at": task.created_at.isoformat(),
        "updated_at": task.updated_at.isoformat()
    }
