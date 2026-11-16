from worker.celery_app import celery_app
import asyncio
import threading
import atexit

_worker_state=threading.local()


def run_async_task(factory):
    """Reuse one event loop per worker thread for Redis/HTTP connection pools."""
    loop=getattr(_worker_state,'loop',None)
    if loop is None or loop.is_closed():
        loop=asyncio.new_event_loop();_worker_state.loop=loop
        asyncio.set_event_loop(loop)
    return loop.run_until_complete(factory())


@atexit.register
def close_worker_loop():
    loop=getattr(_worker_state,'loop',None)
    if loop and not loop.is_closed() and not loop.is_running():
        async def close():
            from services.cache import close_cache_client
            await close_cache_client()
            from services.llm import client
            await client.close()
        try:loop.run_until_complete(close())
        finally:loop.close()

@celery_app.task(name='worker.tasks.process_document_job')
def process_document_job(job_id:int):
    import asyncio
    from services.document_jobs import process_document_job as process
    from config.database import async_engine
    async def run():
        try:return await process(job_id)
        finally:await async_engine.dispose()
    return run_async_task(run)


@celery_app.task(name='worker.tasks.process_memory_task')
def process_memory_task(memory_id: int, content_hash: str):
    from services.memory_index import process_memory
    from config.database import async_engine
    import asyncio
    async def run_task():
        try:
            return await process_memory(memory_id, content_hash)
        finally:
            await async_engine.dispose()
    return run_async_task(run_task)


@celery_app.task(name="worker.tasks.process_note_task")
def process_note_task(page_id: str, revision: int):
    from services.note_index import index_page

    async def run_task():
        try:
            return await index_page(page_id, revision)
        finally:
            await async_engine.dispose()

    return run_async_task(run_task)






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
            # Never bypass lease ownership from this outer error boundary.
            # Persisted queued/processing intent is recovered by the reconciler.
            import logging
            logging.getLogger(__name__).exception('Knowledge worker initialization failed task=%s',task_id)
            raise
        finally:
            # Release SQL connections between jobs; Redis/HTTP pools keep using
            # the worker's live event loop.
            await async_engine.dispose()

    return run_async_task(run_task)


@celery_app.task(name="worker.tasks.process_pdf_to_word_task", queue="document_gpu")
def process_pdf_to_word_task_job(task_id: int):
    from services.pdf_conversion_processor import process_pdf_to_word_task

    async def run_task():
        try:
            return await process_pdf_to_word_task(task_id)
        finally:
            await async_engine.dispose()

    return run_async_task(run_task)
