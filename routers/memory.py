"""长期记忆接口:查看、手动添加、删除。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from services import user_memory
from sqlalchemy import select, func
from models.user_memory import UserMemory, UserMemoryIndex
from services.memory_index import remove_vector
import asyncio
import logging

router = APIRouter(prefix="/api/memory", tags=["memory"])


class MemoryCreate(BaseModel):
    content: str = Field(min_length=2, max_length=user_memory.MAX_MEMORY_CHARS)
    source: str = Field(default="manual", max_length=20)
    protected: bool = False

class MemoryReplace(BaseModel):
    content:str=Field(min_length=2,max_length=user_memory.MAX_MEMORY_CHARS)
    base_hash:str|None=None

@router.post('/{memory_id}/replace')
async def replace(memory_id:int,payload:MemoryReplace,current_user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    try:
        record=await user_memory.replace_memory(db,current_user.userid,memory_id,payload.content,payload.base_hash)
        await db.commit()
        return {'data':{'id':record.id,'content':record.content,'content_hash':record.content_hash,'active':record.active}}
    except ValueError as error:raise HTTPException(409,str(error)) from error


@router.get("")
async def list_memories(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    return {"data": await user_memory.list_memories(db, current_user.userid)}


@router.post("")
async def create_memory(
    payload: MemoryCreate,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    try:
        memory, created = await user_memory.remember(
            db, current_user.userid, payload.content, payload.source,
            protected=payload.protected,
        )
        await db.commit()
    except ValueError as error:
        raise HTTPException(status_code=400, detail=str(error)) from error
    return {
        "id": memory.id,
        "content": memory.content,
        "created": created,
        "message": "已记住" if created else "这条已经记过了",
    }


@router.post('/enhancement')
async def enable_enhancement(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    """Explicitly protect/index existing user-saved records; never extracts chat history."""
    await db.scalar(select(User).where(User.userid == current_user.userid).with_for_update())
    rows = (await db.execute(select(UserMemory).where(UserMemory.user_id == current_user.userid,UserMemory.active.is_(True)))).scalars().all()
    for memory in rows:
        memory.protected = True
        await user_memory.request_index(db, memory, retry=True)
    await db.commit()
    return {'message': '已开启，保存的记忆将在后台建立索引', 'records': len(rows)}


@router.get('/status')
async def enhancement_status(current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    counts = (await db.execute(select(UserMemoryIndex.status, func.count()).join(UserMemory,
        UserMemory.id == UserMemoryIndex.memory_id).where(UserMemory.user_id == current_user.userid)
        .where(UserMemory.active.is_(True))
        .group_by(UserMemoryIndex.status))).all()
    return {'counts': dict(counts)}


@router.get('/{memory_id}')
async def read_memory(memory_id: int, content_hash: str | None = None, current_user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)):
    memory = await db.scalar(select(UserMemory).where(UserMemory.id == memory_id, UserMemory.user_id == current_user.userid))
    if memory is None:
        raise HTTPException(404, '记忆不存在或无权访问')
    if content_hash and memory.content_hash != content_hash:
        raise HTTPException(409, '这条记忆已变化，请重新查看当前记录')
    return {'data': {'id': memory.id, 'content': memory.content, 'content_hash': memory.content_hash,
                     'protected': memory.protected, 'active':memory.active,'supersedes_id':memory.supersedes_id,'created_at': memory.created_at.isoformat()}}


@router.delete("/{memory_id}")
async def delete_memory(
    memory_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    removed = await user_memory.delete_memory(db, current_user.userid, memory_id)
    if not removed:
        raise HTTPException(status_code=404, detail="记忆不存在或无权删除")
    await db.commit()
    try:
        await asyncio.to_thread(remove_vector, memory_id)
    except Exception:
        logging.getLogger('uvicorn.error').warning('memory vector cleanup deferred memory_id=%s', memory_id)
    return {"message": "已删除", "memory_id": memory_id}
