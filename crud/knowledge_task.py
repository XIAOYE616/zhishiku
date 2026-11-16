from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.knowledge_task import KnowledgeTask
from services.knowledge_revision import bump_revision


async def create_task(
    db: AsyncSession,
    user_id: int,
    document_id: int | None = None,
    *, commit: bool = True,
) -> KnowledgeTask:
    task = KnowledgeTask(
        user_id=user_id,
        document_id=document_id,
        status="queued",
        stage="queued",
        progress=0
    )

    db.add(task)
    if document_id is not None:await bump_revision(db,user_id)
    if commit:
        await db.commit()
        await db.refresh(task)
    else:
        await db.flush()

    return task


async def update_task_status(
    db: AsyncSession,
    task_id: int,
    status: str,
    stage: str,
    progress: int,
    error_message: str | None = None
) -> KnowledgeTask | None:
    stmt = select(KnowledgeTask).where(
        KnowledgeTask.id == task_id
    )

    result = await db.execute(stmt)
    task = result.scalar_one_or_none()

    if task is None:
        return None

    task.status = status
    task.stage = stage
    task.progress = progress
    task.error_message = error_message

    await db.commit()
    await db.refresh(task)

    return task

async def get_task_by_id(
    db: AsyncSession,
    task_id: int,
    user_id: int
) -> KnowledgeTask | None:
    stmt = select(KnowledgeTask).where(
        KnowledgeTask.id == task_id,
        KnowledgeTask.user_id == user_id
    )

    result = await db.execute(stmt)
    return result.scalar_one_or_none()
