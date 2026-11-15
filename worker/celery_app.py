import os

from celery import Celery
from dotenv import load_dotenv


load_dotenv()

celery_app = Celery(
    "zhishiku",
    broker=os.getenv(
        "CELERY_BROKER_URL",
        "redis://127.0.0.1:6379/0"
    ),
    backend=os.getenv(
        "CELERY_RESULT_BACKEND",
        "redis://127.0.0.1:6379/1"
    ),
    include=["worker.tasks"]
)

celery_app.conf.update(
    task_serializer="json",
    accept_content=["json"],
    result_serializer="json",
    timezone="Asia/Shanghai",
    enable_utc=False,
    task_routes={
        "worker.tasks.process_pdf_to_word_task": {"queue": "document_gpu"},
    },
)
