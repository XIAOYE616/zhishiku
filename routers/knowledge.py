from pathlib import Path
from uuid import uuid4

from fastapi import (
    APIRouter,
    Depends,
    File,
    HTTPException,
    UploadFile,
)
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from models.knowledge import KnowledgeChunk, KnowledgeDocument
from models.knowledge_graph import KnowledgeRelation
from models.knowledge_task import KnowledgeTask
from starlette.concurrency import run_in_threadpool

from services.vector_store import add_chunks, delete_document_vectors
from services.cache import invalidate_user_rag_cache
from fastapi.responses import FileResponse
from fastapi import Query
from crud.knowledge_search import search_chunks_by_keyword
from crud.knowledge_task import create_task, get_task_by_id
from worker.tasks import process_knowledge_task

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
}
MAX_UPLOAD_SIZE = 10 * 1024 * 1024


@router.get("/documents")
async def list_documents(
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
    result = await db.execute(stmt)

    return {
        "data": [
            {
                "id": document.id,
                "filename": document.filename,
                "file_type": document.file_type,
                "chunk_count": chunk_count,
                "created_at": document.created_at.isoformat()
            }
            for document, chunk_count in result.all()
        ]
    }

#上传文件
@router.post("/upload")
async def upload_document(

    file: UploadFile = File(...),
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    if not file.filename:
        raise HTTPException(status_code=400, detail="请选择文件")
    # 统一取出 然后 全小写 + 去掉点 得到扩展名，方便校验文件类型
    file_type = Path(file.filename).suffix.lower().lstrip(".")

    if file_type not in SUPPORTED_FILE_TYPES:
        raise HTTPException(
            status_code=400,
            detail="目前仅支持 txt、png、jpg、jpeg 文件"
        )

    content = await file.read()

    if not content:
        raise HTTPException(
            status_code=400,
            detail="文件不能为空"
        )

    if len(content) > MAX_UPLOAD_SIZE:
        raise HTTPException(
            status_code=400,
            detail="文件不能超过 10MB"
        )

    UPLOAD_DIR.mkdir(exist_ok=True)  #创建目录，如果已存在也不报错

    saved_name = f"{uuid4().hex}.{file_type}"
    file_path = UPLOAD_DIR / saved_name
    file_path.write_bytes(content)  #把字节数据写入磁盘文件

    document = KnowledgeDocument(
        user_id=current_user.userid,
        filename=file.filename,
        file_path=str(file_path),
        file_type=file_type
    )

    db.add(document)
    await db.commit()

    task = await create_task(
        db=db,
        user_id=current_user.userid,
        document_id=document.id
    )

    process_knowledge_task.delay(task.id)  #.delay() 的作用是：把任务发送到 Redis


    return {
        "message": "文件上传成功，正在后台处理",
        "document_id": document.id,
        "filename": document.filename,
        "task_id": task.id,
        "status": task.status,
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
        )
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
    stmt = select(KnowledgeDocument).where(
        KnowledgeDocument.id == document_id,
        KnowledgeDocument.user_id == current_user.userid
    )

    result = await db.execute(stmt)
    document = result.scalar_one_or_none()

    if document is None:
        raise HTTPException(
            status_code=404,
            detail="文件不存在或无权删除"
        )
#删除
    await run_in_threadpool(
        delete_document_vectors,
        document.id
    )

    # Relations and tasks reference the document's chunks/document.
    await db.execute(
        delete(KnowledgeRelation).where(
            KnowledgeRelation.document_id == document.id
        )
    )
    await db.execute(
        delete(KnowledgeTask).where(
            KnowledgeTask.document_id == document.id
        )
    )
    stmt = delete(KnowledgeChunk).where(
        KnowledgeChunk.document_id == document.id
    )
    await db.execute(stmt)
    file_path = Path(document.file_path)
    await db.delete(document)
    await db.commit()

    await invalidate_user_rag_cache(current_user.userid)

    if file_path.exists():
        file_path.unlink()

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
