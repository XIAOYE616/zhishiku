"""Lease ownership, heartbeats and replay of persisted task intent."""
import asyncio
import json
import logging
import secrets
from contextlib import suppress
from datetime import datetime, timedelta
from sqlalchemy import select, update, or_
from config.database import AsyncSessionLocal
from models.knowledge_task import KnowledgeTask
from models.document_job import DocumentJob
from services.knowledge_revision import lock_owner,bump_revision

logger = logging.getLogger(__name__)
LEASE_SECONDS = 120


class LeaseLost(RuntimeError):
    pass


class OwnedTask:
    def __init__(self, model, task, sessions):
        self.sessions=sessions
        self.model, self.id, self.token = model, task.id, task.lease_token
        self.user_id, self.document_id = task.user_id, task.document_id
        self.checkpoint = json.loads(task.checkpoint_json or '{}')
        self.kind = getattr(task, 'kind', 'index')

    async def lock(self, db):
        task = await db.scalar(select(self.model).where(self.model.id == self.id,self.model.status=='processing',self.model.lease_token==self.token).with_for_update().execution_options(populate_existing=True))
        if not task or task.status != 'processing' or task.lease_token != self.token:
            raise LeaseLost('Task cancelled or lease superseded')
        return task

    async def progress(self, stage, percent, checkpoint=None, *, status='processing', error=None, result=None):
        async with self.sessions() as db:
            publishing=self.model is KnowledgeTask and status=='completed'
            if publishing:await lock_owner(db,self.user_id)
            task = await self.lock(db)
            task.stage, task.progress, task.status, task.error_message = stage, percent, status, error
            task.heartbeat_at, task.updated_at = datetime.now(), datetime.now()
            if checkpoint is not None:
                self.checkpoint = checkpoint
                task.checkpoint_json = json.dumps(checkpoint, ensure_ascii=False)
            if result is not None:
                task.result_json = json.dumps(result, ensure_ascii=False)
            if publishing:await bump_revision(db,self.user_id)
            await db.commit()

    async def heartbeat(self):
        while True:
            await asyncio.sleep(15)
            async with self.sessions() as db:
                changed = await db.execute(update(self.model).where(self.model.id == self.id,
                    self.model.status == 'processing', self.model.lease_token == self.token).values(heartbeat_at=datetime.now()))
                await db.commit()
                if changed.rowcount != 1:
                    return


async def claim(model, task_id, sessions=None):
    sessions=sessions or AsyncSessionLocal
    async with sessions() as db:
        token = secrets.token_hex(16)
        changed = await db.execute(update(model).where(model.id == task_id, model.status == 'queued').values(
            status='processing', lease_token=token, heartbeat_at=datetime.now(), attempts=model.attempts + 1, error_message=None))
        if changed.rowcount != 1:
            await db.rollback(); return None
        await db.commit()
        return OwnedTask(model, await db.get(model, task_id),sessions)


async def recover_and_dispatch():
    from worker.tasks import process_knowledge_task, process_document_job
    now, cutoff = datetime.now(), datetime.now() - timedelta(seconds=LEASE_SECONDS)
    for model, worker in [(KnowledgeTask, process_knowledge_task), (DocumentJob, process_document_job)]:
        jobs = []
        async with AsyncSessionLocal() as db:
            rows = (await db.scalars(select(model).where(model.status.in_(['processing', 'queued'])).limit(100).with_for_update(skip_locked=True))).all()
            for row in rows:
                try:
                    checkpoint = json.loads(row.checkpoint_json or '{}')
                    if not isinstance(checkpoint,dict):raise ValueError('invalid checkpoint')
                except (ValueError,TypeError):
                    row.status,row.error_message='failed','任务检查点损坏，原文件已保留，请检查日志后重建'
                    continue
                if row.status == 'processing':
                    if (row.heartbeat_at or row.updated_at) > cutoff: continue
                    if model is DocumentJob and checkpoint.get('remote_pending'):
                        from services.document_jobs import has_journal
                        if has_journal(row.id,checkpoint):
                            checkpoint['remote_pending']=False
                            row.checkpoint_json=json.dumps(checkpoint)
                    if checkpoint.get('remote_pending') or (model is KnowledgeTask and row.stage == 'graph'):
                        row.status, row.error_message = 'needs_attention', '上次云端调用结果未知，已停止自动重发；请核对后再操作'
                    elif row.attempts >= 3:
                        row.status, row.error_message = 'failed', '任务多次中断，原文件和检查点已保留，请检查日志后重试'
                    else:
                        row.status, row.dispatched_at = 'queued', None
                    row.lease_token = None
                if row.status == 'queued' and (not row.dispatched_at or (now-row.dispatched_at).total_seconds() >= 60):
                    row.dispatched_at = now
                    jobs.append(row.id)
            await db.commit()
        for job_id in jobs:
            try:
                await asyncio.to_thread(worker.apply_async, args=[job_id], retry=False)
            except Exception:
                logger.warning('Broker unavailable; durable %s task=%s retained', model.__name__, job_id)


async def reconciliation_loop():
    while True:
        try:
            await recover_and_dispatch()
        except Exception:
            logger.exception('Document task reconciliation failed')
        await asyncio.sleep(15)
