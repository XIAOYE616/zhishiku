from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.conversation_summary import ConversationSummary


async def get_conversation_summary(
    db: AsyncSession,
    conversation_id: int
):
    stmt = select(ConversationSummary).where(
        ConversationSummary.conversation_id == conversation_id
    )

    result = await db.execute(stmt)
    return result.scalar_one_or_none()


async def save_conversation_summary(
    db: AsyncSession,
    conversation_id: int,
    content: str,
    last_message_id: int
):
    summary = await get_conversation_summary(
        db,
        conversation_id
    )

    if summary is None:
        summary = ConversationSummary(
            conversation_id=conversation_id,
            content=content,
            last_message_id=last_message_id
        )
        db.add(summary)
    else:
        summary.content = content
        summary.last_message_id = last_message_id

    await db.commit()
    await db.refresh(summary)

    return summary