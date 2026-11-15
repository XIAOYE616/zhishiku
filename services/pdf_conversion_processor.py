import asyncio
import time
import logging
from datetime import datetime, timedelta
from pathlib import Path

from sqlalchemy import select, update

from config.database import AsyncSessionLocal
from models.pdf_conversion_task import PdfConversionTask
from services.pdf_to_word import (
    PdfConversionError,
    convert_document_to_docx,
    inspect_conversion_file,
    remove_managed_conversion_file,
)

RESULT_RETENTION = timedelta(hours=24)


async def process_pdf_to_word_task(task_id: int) -> None:
    async with AsyncSessionLocal() as db:
        result = await db.execute(
            select(PdfConversionTask).where(PdfConversionTask.id == task_id)
        )
        task = result.scalar_one_or_none()
        if task is None:
            return
        claim = await db.execute(update(PdfConversionTask).where(PdfConversionTask.id == task_id,
            PdfConversionTask.status == "queued").values(status="processing", stage="validating", progress=10))
        if claim.rowcount != 1:
            await db.rollback()
            return
        await db.commit()
        await db.refresh(task)

        source_path = Path(task.source_path)
        result_path = Path(task.result_path) if task.result_path else None
        started_at = time.perf_counter()

        def set_duration() -> None:
            task.duration_ms = max(0, round((time.perf_counter() - started_at) * 1000))

        try:
            task.status = "processing"
            task.stage = "validating"
            task.progress = 10
            task.error_message = None
            await db.commit()

            task.stage = "converting"
            task.progress = 25
            await db.commit()
            if result_path is None:
                raise RuntimeError("转换结果路径缺失")
            inspection = await asyncio.to_thread(inspect_conversion_file, source_path)
            if inspection.is_scanned_pdf or inspection.input_type != "pdf":
                task.stage = "layout_recognition"
                task.progress = 55
                await db.commit()
            loop = asyncio.get_running_loop()

            def report_progress(stage: str, progress: int) -> None:
                # The synchronous engine runs in a worker thread. Persisting progress
                # remains the async task's responsibility, so only the final stages
                # are stored below; this callback reserves the conversion contract.
                del stage, progress

            conversion_result = await loop.run_in_executor(
                None,
                convert_document_to_docx,
                source_path,
                result_path,
                report_progress,
            )

            task.stage = "writing_docx"
            task.progress = 95
            await db.commit()
            task.status = "completed"
            task.stage = "completed"
            task.progress = 100
            task.conversion_mode = conversion_result.conversion_mode
            task.quality_level = conversion_result.quality_level
            task.quality_notes = conversion_result.quality_notes
            task.page_count = conversion_result.page_count
            task.used_device = conversion_result.used_device
            set_duration()
            task.expires_at = datetime.now() + RESULT_RETENTION
            await db.commit()
        except PdfConversionError as error:
            await db.rollback()
            task = await db.get(PdfConversionTask, task_id)
            await db.refresh(task)
            task.status = "failed"
            task.stage = "failed"
            task.progress = 100
            task.error_message = str(error)
            set_duration()
            task.expires_at = datetime.now() + RESULT_RETENTION
            if result_path is not None:
                remove_managed_conversion_file(result_path)
            await db.commit()
        except Exception:
            logging.getLogger(__name__).exception("转 Word 任务失败 task=%s", task_id)
            await db.rollback()
            task = await db.get(PdfConversionTask, task_id)
            await db.refresh(task)
            task.status = "failed"
            task.stage = "failed"
            task.progress = 100
            task.error_message = "高保真转 Word 任务失败，请稍后重试"
            set_duration()
            task.expires_at = datetime.now() + RESULT_RETENTION
            if result_path is not None:
                remove_managed_conversion_file(result_path)
            await db.commit()
        finally:
            remove_managed_conversion_file(source_path)
