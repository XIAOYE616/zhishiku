from sqlalchemy.ext.asyncio import AsyncSession



from sqlalchemy import select, delete
from models.chat import Conversation, Message


#创建对话
async def create_conversation(db: AsyncSession,user_id: int,title:str):
    conversation = Conversation(
        user_id=user_id,
        title=title,
    )
    db.add(conversation)
    await db.commit()
    await db.refresh(conversation)
    return conversation

#查询所有对话
async def get_conversations(db: AsyncSession,user_id: int):
    stmt =(
        select(Conversation)
        .where(Conversation.user_id == user_id)
        .order_by(Conversation.created_at.desc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()

#检查对话
async def get_conversation_by_id(db: AsyncSession,conversation_id: int,user_id: int):
    stmt = (
        select(Conversation)
        .where(
            Conversation.user_id == user_id,
            Conversation.id == conversation_id
        )
    )
    result = await db.execute(stmt)
    return result.scalar_one_or_none()

#删除对话
async def delete_conversation(
    db: AsyncSession,
    conversation_id: int,
    user_id: int
):
    conversation = await get_conversation_by_id(
        db,
        conversation_id,
        user_id
    )

    if conversation is None:
        return None

    stmt = delete(Message).where(
        Message.conversation_id == conversation.id
    )
    await db.execute(stmt)

    await db.delete(conversation)
    await db.commit()

    return conversation_id
