from worker.celery_app import celery_app


@celery_app.task(name="worker.tasks.add")
def add(x: int, y: int) -> int:
    return x + y






import asyncio

from config.database import async_engine
from services.knowledge_processor import (
    process_knowledge_document
)
from worker.celery_app import celery_app


@celery_app.task(
    name="worker.tasks.process_knowledge_task"
)
def process_knowledge_task(task_id: int):
    async def run_task():
        try:
            return await process_knowledge_document(task_id)
        finally:
            # Celery creates a fresh event loop for each asyncio.run call.
            # Dispose pooled aiomysql connections before that loop closes.
            await async_engine.dispose()

    return asyncio.run(run_task())
