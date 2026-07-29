from pathlib import Path
from uuid import uuid4

from fastapi import APIRouter, Depends, File, HTTPException, UploadFile
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from models.knowledge import KnowledgeChunk, KnowledgeDocument
from utils.text_splitter import split_text
from starlette.concurrency import run_in_threadpool

from services.embedding import embed_texts
from services.vector_store import add_chunks, delete_document_vectors
from PIL import UnidentifiedImageError
from fastapi.responses import FileResponse
from services.ocr import extract_text_from_image
from services.document_parser import (
    extract_text_from_docx,
    extract_text_from_pdf,
)
from fastapi import Query
from crud.knowledge_search import search_chunks_by_keyword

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

    if file_type == "txt":
        try:
            text = content.decode("utf-8")
        except UnicodeDecodeError:
            raise HTTPException(
                status_code=400,
                detail="TXT 文件必须使用 UTF-8 编码"
            )

    elif file_type in {"png", "jpg", "jpeg"}:
        try:
            text = await run_in_threadpool(
                extract_text_from_image,
                content
            )
        except UnidentifiedImageError:
            raise HTTPException(
                status_code=400,
                detail="无法读取图片文件"
            )
        except Exception as error:
            raise HTTPException(
                status_code=500,
                detail=f"OCR 识别失败：{error}"
            )

    elif file_type == "docx":
        try:
            text = await run_in_threadpool(     #run_in_threadpool放进线程池执行 DOCX、PDF 读取和扫描 PDF 的 OCR 都可能阻塞，不能直接在 FastAPI 异步接口里运行
                extract_text_from_docx,
                content
            )
        except Exception as error:
            raise HTTPException(
                status_code=400,
                detail=f"Word 文档解析失败：{error}"
            )

    elif file_type == "pdf":
        try:
            text = await run_in_threadpool(      #run_in_threadpool放进线程池执行 DOCX、PDF 读取和扫描 PDF 的 OCR 都可能阻塞，不能直接在 FastAPI 异步接口里运行
                extract_text_from_pdf,
                content
            )
        except ValueError as error:
            raise HTTPException(
                status_code=400,
                detail=str(error)
            )
        except Exception as error:
            raise HTTPException(
                status_code=500,
                detail=f"PDF 解析失败：{error}"
            )

    if not text.strip():
        raise HTTPException(
            status_code=400,
            detail="文件中没有识别到可用文字"
        )

    chunks = split_text(text)

    if not chunks:
        raise HTTPException(
            status_code=400,
            detail="文件切分后没有可用文本"
        )



    if not content:
        raise HTTPException(status_code=400, detail="文件不能为空")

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
    await db.flush()  #flush() 会先把 KnowledgeDocument 写入数据库并得到 document.id，但还没有真正提交事务。
    chunk_objects = []  #保存每一个刚创建的 KnowledgeChunk 对象

    for index, chunk in enumerate(chunks):
        chunk_obj = KnowledgeChunk(
            document_id=document.id,
            content=chunk,
            chunk_index=index
        )

        db.add(chunk_obj)
        chunk_objects.append(chunk_obj)

    # Flush the chunks so MySQL assigns an id to every chunk object.
    await db.flush()

    chunk_ids = [chunk_obj.id for chunk_obj in chunk_objects]

    # Process large documents in small batches to avoid exhausting GPU memory.
    batch_size = 32
    for start in range(0, len(chunks), batch_size):
        batch_chunks = chunks[start:start + batch_size]
        batch_chunk_ids = chunk_ids[start:start + batch_size]

        embeddings = await run_in_threadpool(embed_texts, batch_chunks)
        await run_in_threadpool(
            add_chunks,
            current_user.userid,
            document.id,
            batch_chunk_ids,
            batch_chunks,
            embeddings,
        )

    await db.commit()
    await db.refresh(document)

    return {
        "message": "文件上传并切分成功",
        "document_id": document.id,
        "filename": document.filename,
        "chunk_count": len(chunks)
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
    stmt = delete(KnowledgeChunk).where(
        KnowledgeChunk.document_id == document.id
    )
    await db.execute(stmt)
    file_path = Path(document.file_path)
    await db.delete(document)
    await db.commit()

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