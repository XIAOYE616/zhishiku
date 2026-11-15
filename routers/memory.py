"""长期记忆接口:查看、手动添加、删除。"""
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from services import user_memory

router = APIRouter(prefix="/api/memory", tags=["memory"])


class MemoryCreate(BaseModel):
    content: str = Field(min_length=2, max_length=500)
    source: str = Field(default="manual", max_length=20)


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
            db, current_user.userid, payload.content, payload.source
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
    return {"message": "已删除", "memory_id": memory_id}
