from datetime import datetime

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from models.pdf_conversion_task import PdfConversionTask
from services.pdf_to_word import remove_managed_conversion_file


async def get_pdf_conversion_task(
    db: AsyncSession, task_id: int, user_id: int
) -> PdfConversionTask | None:
    result = await db.execute(
        select(PdfConversionTask).where(
            PdfConversionTask.id == task_id,
            PdfConversionTask.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def cleanup_expired_pdf_conversion_tasks(db: AsyncSession) -> int:
    result = await db.execute(
        select(PdfConversionTask).where(
            PdfConversionTask.expires_at.is_not(None),
            PdfConversionTask.expires_at <= datetime.now(),
        )
    )
    tasks = list(result.scalars())
    for task in tasks:
        remove_managed_conversion_file(task.source_path)
        remove_managed_conversion_file(task.result_path)
        await db.delete(task)
    if tasks:
        await db.commit()
    return len(tasks)
