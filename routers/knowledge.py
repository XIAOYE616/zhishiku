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


router = APIRouter(
    prefix="/api/knowledge",
    tags=["knowledge"]
)

UPLOAD_DIR = Path("uploads")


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

    file_type = Path(file.filename).suffix.lower().lstrip(".")  #统一取出 然后 全小写 + 去掉点 得到扩展名，方便校验文件类型

    if file_type != "txt":
        raise HTTPException(status_code=400, detail="目前仅支持 txt 文件")

    content = await file.read()  #把上传的文件内容读出来
    try:
        text = content.decode("utf-8")
    except UnicodeDecodeError:
        raise HTTPException(
            status_code=400,
            detail="TXT 文件必须使用 UTF-8 编码"
        )
    #切分文件
    chunks = split_text(text)

    if not chunks:
        raise HTTPException(
            status_code=400,
            detail="文件中没有可用文本"
        )

    if not content:
        raise HTTPException(status_code=400, detail="文件不能为空")

    UPLOAD_DIR.mkdir(exist_ok=True)  #创建目录，如果已存在也不报错

    saved_name = f"{uuid4().hex}.txt"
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
