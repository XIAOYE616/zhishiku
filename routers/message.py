from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from crud.message import delete_message
from dependencies.auth import get_current_user
from models.user import User
from crud.message import get_message_by_id
from services.conversation_lock import conversation_lease


router = APIRouter(
    prefix="/api/messages",
    tags=["messages"]
)


@router.delete("/{message_id}")
async def delete_message_api(
    message_id: int,
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db)
):
    owned=await get_message_by_id(db,message_id,current_user.userid)
    if owned is None:raise HTTPException(404,'消息不存在或无权删除')
    async with conversation_lease(current_user.userid,owned.conversation_id):
        deleted_message_id = await delete_message(db,message_id,current_user.userid)

    if deleted_message_id is None:
        raise HTTPException(
            status_code=404,
            detail="消息不存在或无权删除"
        )

    return {
        "message": "删除消息成功",
        "message_id": deleted_message_id
    }
