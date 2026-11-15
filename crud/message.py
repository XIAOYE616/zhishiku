
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from models.chat import Conversation, Message
#保存消息
async def create_message(db: AsyncSession,conversation_id: int,role: str,content: str,sources: list | None = None):
    message = Message(
        conversation_id=conversation_id,
        role=role,
        content=content,
        sources_json=sources
    )
    db.add(message)
    from sqlalchemy import update
    from datetime import datetime
    await db.execute(update(Conversation).where(Conversation.id==conversation_id).values(updated_at=datetime.now()))
    await db.commit()
    await db.refresh(message)
    return message

#查询消息
async def get_messages(db: AsyncSession,conversation_id: int):
    stmt = (
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    result = await db.execute(stmt)
    return result.scalars().all()

#按id查询消息
async def get_message_by_id(
    db: AsyncSession,
    message_id: int,
    user_id: int
):
    stmt = (
        select(Message)
        .join(
            Conversation,
            Message.conversation_id == Conversation.id
        )
        .where(
            Message.id == message_id,
            Conversation.user_id == user_id
        )
    )

    result = await db.execute(stmt)
    return result.scalar_one_or_none()

#删除消息
async def delete_message(
    db: AsyncSession,
    message_id: int,
    user_id: int
):
    message = await get_message_by_id(
        db,
        message_id,
        user_id
    )

    if message is None:
        return None

    from sqlalchemy import delete
    from models.conversation_summary import ConversationSummary
    await db.execute(delete(ConversationSummary).where(
        ConversationSummary.conversation_id == message.conversation_id,
        ConversationSummary.last_message_id >= message.id
    ))

    await db.delete(message)
    await db.commit()

    return message_id
