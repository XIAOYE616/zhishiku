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
        .order_by(Conversation.updated_at.desc(), Conversation.id.desc())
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

    from models.conversation_summary import ConversationSummary
    from models.device_terminal import TerminalState, VoiceTurn
    from sqlalchemy import update
    await db.execute(delete(ConversationSummary).where(ConversationSummary.conversation_id==conversation.id))
    from sqlalchemy import inspect
    tables=await (await db.connection()).run_sync(lambda c:inspect(c).get_table_names())
    if VoiceTurn.__tablename__ in tables:
        await db.execute(delete(VoiceTurn).where(VoiceTurn.conversation_id==conversation.id))
    if TerminalState.__tablename__ in tables:
        await db.execute(update(TerminalState).where(TerminalState.conversation_id==conversation.id).values(conversation_id=None))

    stmt = delete(Message).where(
        Message.conversation_id == conversation.id
    )
    await db.execute(stmt)

    await db.delete(conversation)
    await db.commit()

    return conversation_id
