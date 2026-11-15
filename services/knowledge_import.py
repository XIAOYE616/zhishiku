"""把聊天记录文件转成知识库资料(文档 + 切分任务)。"""
from __future__ import annotations

import hashlib
import json
from datetime import datetime
from pathlib import Path
from uuid import uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from crud.knowledge_task import create_task
from models.knowledge import KnowledgeDocument
from models.knowledge_task import KnowledgeTask
from models.user import User
from services.chat_import import ChatConversation, parse_chat, to_markdown
from services.cache import invalidate_user_rag_cache

UPLOAD_DIR = Path("uploads")
MAX_CONVERSATIONS = 20


def _content_hash(payload: bytes) -> str:
    return hashlib.sha256(payload).hexdigest()


def _safe_filename(source: str, title: str) -> str:
    cleaned = "".join(ch for ch in title if ch not in '\\/:*?"<>|\r\n\t').strip()
    cleaned = cleaned[:60] or "聊天记录"
    return f"{source}-{cleaned}.md"


async def import_chat_documents(
    db: AsyncSession,
    user_id: int,
    content: bytes,
    filename: str = "",
    source: str = "豆包",
    title: str | None = None,
) -> dict:
    """解析并入库。返回每份资料的 document_id / task_id 和总体统计。"""
    conversations = parse_chat(content, filename)
    if not conversations:
        raise ValueError(
            "没有识别到聊天内容。支持:豆包/微信复制出的对话文本、"
            "导出的 JSON(含 ChatGPT conversations.json)、另存的 HTML 网页。"
        )

    conversations = conversations[:MAX_CONVERSATIONS]
    UPLOAD_DIR.mkdir(exist_ok=True)
    results = []
    total_turns = 0

    await db.scalar(select(User).where(User.userid == user_id).with_for_update())
    created_paths = []
    try:
        for index, conversation in enumerate(conversations):
            turns = conversation.turns
            total_turns += len(turns)
            if title and len(conversations) == 1:
                conversation.title = title.strip()

            markdown = to_markdown(conversation, source=source)
            payload = markdown.encode("utf-8")
            digest = _content_hash(payload)

            existing = (
                await db.execute(
                    select(KnowledgeDocument).where(
                        KnowledgeDocument.user_id == user_id,
                        KnowledgeDocument.content_hash == digest,
                    ).with_for_update()
                )
            ).scalars().first()
            if existing is not None:
                latest = await db.scalar(select(KnowledgeTask).where(KnowledgeTask.document_id == existing.id,
                    KnowledgeTask.user_id == user_id).order_by(KnowledgeTask.id.desc()).limit(1).with_for_update())
                retry = await create_task(db, user_id, existing.id, commit=False) if latest and latest.status == "failed" else None
                results.append(
                    {
                        "document_id": existing.id,
                        "filename": existing.filename,
                        "status": "retrying" if retry else "duplicate",
                        "task_id": retry.id if retry else None,
                        "turns": len(turns),
                    }
                )
                continue

            stored_name = f"{uuid4().hex}.md"
            file_path = UPLOAD_DIR / stored_name
            created_paths.append(file_path)
            file_path.write_bytes(payload)

            meta = {
                "source": source,
                "title": conversation.plain_title(),
                "turns": len(turns),
                "started_at": conversation.started_at,
                "ended_at": conversation.ended_at,
                "imported_at": datetime.now().isoformat(timespec="seconds"),
            }
            document = KnowledgeDocument(
                user_id=user_id,
                filename=_safe_filename(source, conversation.plain_title())[:255],
                file_path=str(file_path),
                file_type="txt",
                content_hash=digest,
                source_kind="chat",
                meta_json=json.dumps(meta, ensure_ascii=False),
            )
            db.add(document)
            await db.flush()

            task = await create_task(db=db, user_id=user_id, document_id=document.id, commit=False)

            results.append(
                {
                    "document_id": document.id,
                    "task_id": task.id,
                    "filename": document.filename,
                    "status": "created",
                    "turns": len(turns),
                    "title": conversation.plain_title(),
                    "time_range": _range(conversation),
                }
            )
        await db.commit()
    except BaseException:
        await db.rollback()
        for path in created_paths:
            path.unlink(missing_ok=True)
        raise

    if not results:
        raise ValueError("这批聊天记录没有可导入的内容。")

    await invalidate_user_rag_cache(user_id)

    return {
        "documents": results,
        "conversations": len(results),
        "turns": total_turns,
        "source": source,
    }


def _range(conversation: ChatConversation) -> str:
    start, end = conversation.started_at, conversation.ended_at
    if start and end and start != end:
        return f"{start} ~ {end}"
    return start or end or ""


async def dispatch_tasks(task_ids: list[int]) -> str:
    """Use durable workers only; do not silently start billable web-process jobs."""
    if not task_ids:
        return "none"
    import asyncio
    import logging
    from worker.tasks import process_knowledge_task
    from config.database import AsyncSessionLocal
    from crud.knowledge_task import update_task_status
    failed = False
    for task_id in task_ids:
        try:
            await asyncio.to_thread(process_knowledge_task.apply_async, args=[task_id], retry=False)
        except Exception:
            failed = True
            logging.getLogger(__name__).exception("聊天资料队列投递失败 task=%s", task_id)
            async with AsyncSessionLocal() as db:
                await update_task_status(db, task_id, "failed", "queued", 0,
                    "后台队列暂不可用，资料已保存；恢复服务后请重新上传以重试")
    return "partial_failure" if failed else "queued"
