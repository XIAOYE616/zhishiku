
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from dependencies.auth import get_current_user
from models.user import User
from schemas.conversation import ConversationCreate
from fastapi import APIRouter, Depends, HTTPException
from crud.conversation import (
    create_conversation,
    delete_conversation,
    get_conversation_by_id,
    get_conversations
)
from crud.message import get_messages
from services.conversation_lock import conversation_lease


router = APIRouter(
    prefix="/api/conversations",
    tags=["conversations"]
)

from pydantic import BaseModel, Field, field_validator


class ConversationRename(BaseModel):
    title: str = Field(min_length=1,max_length=225)

    @field_validator('title')
    @classmethod
    def clean_title(cls,value):
        value=' '.join(value.split())
        if not value:raise ValueError('请输入会话名称')
        return value


@router.patch('/{conversation_id}')
async def rename_conversation(conversation_id:int,data:ConversationRename,current_user:User=Depends(get_current_user),db:AsyncSession=Depends(get_db)):
    from datetime import datetime
    conversation=await get_conversation_by_id(db,conversation_id,current_user.userid)
    if conversation is None:raise HTTPException(404,'会话不存在或无权访问')
    conversation.title=data.title
    conversation.updated_at=datetime.now()
    await db.commit()
    return {'data':{'id':conversation.id,'title':conversation.title,'updated_at':conversation.updated_at.isoformat()}}

#创建对话
@router.post("")
async def create_conversation_api(data: ConversationCreate,current_user: User = Depends(get_current_user),db: AsyncSession = Depends(get_db)):
    conversation = await create_conversation(db,current_user.userid,data.title)
    return {
        "message": "创建会话成功",
        "data": {
            "id": conversation.id,
            "title": conversation.title
        }
    }

#得到对话
@router.get("")
async def get_conversations_api(db: AsyncSession = Depends(get_db),current_user: User = Depends(get_current_user)):
    conversations = await get_conversations(db,current_user.userid)
    data = []

    for conversation in conversations:
        data.append(
            {
                "id": conversation.id,
                "title": conversation.title,
                "created_at": conversation.created_at.isoformat(),
                "updated_at": conversation.updated_at.isoformat()
            }
        )

    return {
        "message": "获取会话列表成功",
        "data": data
    }

#加载消息
@router.get("/{conversation_id}/messages")
async def get_conversation_messages(conversation_id: int,current_user: User = Depends(get_current_user),db: AsyncSession = Depends(get_db)):
    conversation = await get_conversation_by_id(
        db,
        conversation_id,
        current_user.userid
    )

    if conversation is None:
        raise HTTPException(
            status_code=404,
            detail="会话不存在或无权访问"
        )

    messages = await get_messages(
        db,
        conversation.id
    )

    data = []

    for message in messages:
        data.append(
            {
                "id": message.id,
                "role": message.role,
                "content": message.content,
                "sources": message.sources_json or [],
                "created_at": message.created_at.isoformat()
            }
        )

    return {
        "message": "获取消息成功",
        "data": data
    }

#删除对话
@router.delete("/{conversation_id}")
async def delete_conversation_api(
    conversation_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    async with conversation_lease(current_user.userid,conversation_id):
        deleted_conversation_id = await delete_conversation(db,conversation_id,current_user.userid)

    if deleted_conversation_id is None:
        raise HTTPException(
            status_code=404,
            detail="会话不存在或无权删除"
        )

    return {
        "message": "删除会话成功",
        "conversation_id": deleted_conversation_id
    }

