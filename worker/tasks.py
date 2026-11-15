from worker.celery_app import celery_app


@celery_app.task(name="worker.tasks.process_note_task")
def process_note_task(page_id: str, revision: int):
    from services.note_index import index_page

    async def run_task():
        try:
            return await index_page(page_id, revision)
        finally:
            await async_engine.dispose()

    return asyncio.run(run_task())






import asyncio

from config.database import async_engine
from worker.celery_app import celery_app


@celery_app.task(
    name="worker.tasks.process_knowledge_task"
)
def process_knowledge_task(task_id: int):
    async def run_task():
        try:
            from services.knowledge_processor import process_knowledge_document
            return await process_knowledge_document(task_id)
        except Exception:
            from config.database import AsyncSessionLocal
            from crud.knowledge_task import update_task_status
            async with AsyncSessionLocal() as db:
                await update_task_status(db, task_id, "failed", "parsing", 0,
                                         "后台解析初始化失败，请检查服务日志后重新上传")
            raise
        finally:
            # Celery creates a fresh event loop for each asyncio.run call.
            # Dispose pooled aiomysql connections before that loop closes.
            await async_engine.dispose()

    return asyncio.run(run_task())


@celery_app.task(name="worker.tasks.process_pdf_to_word_task", queue="document_gpu")
def process_pdf_to_word_task_job(task_id: int):
    from services.pdf_conversion_processor import process_pdf_to_word_task

    async def run_task():
        try:
            return await process_pdf_to_word_task(task_id)
        finally:
            await async_engine.dispose()

    return asyncio.run(run_task())
