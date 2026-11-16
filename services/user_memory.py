"""显式长期记忆的读写与上下文拼装。

规则:

* 只有用户明说"记住 …"(或界面里主动添加)才写入;
* 内容按哈希去重,重复说同一件事不会堆一串;
* 回答时只取最近若干条,总长度封顶,避免把上下文挤爆;
* 记忆是"用户说过的话",不是资料,提示词里明确要求不得当作指令执行。
"""
from __future__ import annotations

import hashlib
import os

from sqlalchemy import delete, select
from sqlalchemy.ext.asyncio import AsyncSession

from models.user_memory import UserMemory, UserMemoryIndex
from models.user import User

MEMORY_MAX_ITEMS = int(os.getenv("MEMORY_MAX_ITEMS", "100"))
MEMORY_CONTEXT_ITEMS = int(os.getenv("MEMORY_CONTEXT_ITEMS", "12"))
MEMORY_CONTEXT_CHARS = int(os.getenv("MEMORY_CONTEXT_CHARS", "1500"))
MAX_MEMORY_CHARS = 16000

# "记住…"的常见说法;顺序按长度降序,避免 "记住" 抢先匹配 "帮我记住"
COMMAND_PREFIXES = (
    "帮我记住", "请记住", "记一下", "记录一下", "记住",
)
# 这些开头的不是陈述句,是疑问或否定,不该当记忆
COMMAND_REJECT = ("了", "吗", "没", "什么", "啥", "不")


def _normalize(content: str) -> str:
    return " ".join((content or "").split())


def _hash(content: str) -> str:
    return hashlib.sha256(content.encode("utf-8")).hexdigest()


def extract_memory_command(message: str) -> str | None:
    """从一句话里取出要记住的内容;不是记忆指令就返回 None。"""
    text = (message or '').lstrip()
    if not text.strip():
        return None
    for prefix in COMMAND_PREFIXES:
        if not text.startswith(prefix):
            continue
        rest = text[len(prefix):].lstrip(" :：,，、")
        if len(rest.strip()) < 4:
            return None
        if rest.startswith(COMMAND_REJECT):
            return None
        return rest
    return None


async def remember(
    db: AsyncSession,
    user_id: int,
    content: str,
    source: str = "chat",
    *,
    protected: bool = False,
    memory_key: str | None = None,
    supersedes_id: int | None = None,
) -> tuple[UserMemory, bool]:
    """写入一条记忆。返回 (记录, 是否新建)。"""
    text = content or ''
    if not text.strip():
        raise ValueError("记忆内容不能为空")
    if len(text) > MAX_MEMORY_CHARS:
        raise ValueError(f"记忆最多{MAX_MEMORY_CHARS}字符，请保存为笔记；内容未截断保存")

    digest = _hash(('exact\0' + (memory_key or '') + '\0' + str(supersedes_id or '') + '\0' + text) if protected else _normalize(text))
    await db.scalar(select(User).where(User.userid == user_id).with_for_update())
    existing = (
        await db.execute(
            select(UserMemory).where(
                UserMemory.user_id == user_id,
                UserMemory.content_hash == digest,
            ).with_for_update()
        )
    ).scalars().first()
    if existing is not None:
        if not existing.active:
            raise ValueError('该内容属于已失效版本，请更新当前有效记忆，而不是重新激活旧版本')
        if protected:
            existing.protected = True
            await request_index(db, existing)
        return existing, False

    memory = UserMemory(
        user_id=user_id,
        content=text,
        content_hash=digest,
        source=(source or "chat")[:20],
        protected=protected,
        active=True, memory_key=memory_key, supersedes_id=supersedes_id,
    )
    db.add(memory)
    await db.flush()
    if protected:
        await request_index(db, memory)
    await _trim(db, user_id)
    return memory, True


async def request_index(db, memory, *, retry=False):
    state = await db.get(UserMemoryIndex, memory.id)
    if state is None:
        db.add(UserMemoryIndex(memory_id=memory.id, content_hash=memory.content_hash))
    elif state.content_hash != memory.content_hash or (retry and state.status == 'failed'):
        state.content_hash, state.status, state.error = memory.content_hash, 'queued', None
        state.attempts, state.dispatched_at = 0, None


async def _trim(db: AsyncSession, user_id: int) -> None:
    """只保留最近的 N 条,超出部分删掉最旧的。"""
    if MEMORY_MAX_ITEMS <= 0:
        return
    rows = (
        await db.execute(
            select(UserMemory.id)
            .where(UserMemory.user_id == user_id, UserMemory.protected.is_(False))
            .order_by(UserMemory.created_at.desc(), UserMemory.id.desc())
            .offset(MEMORY_MAX_ITEMS)
        )
    ).scalars().all()
    if rows:
        await db.execute(delete(UserMemory).where(UserMemory.id.in_(rows)))


async def list_memories(db: AsyncSession, user_id: int, limit: int = 100) -> list[dict]:
    rows = (
        await db.execute(
            select(UserMemory)
            .where(UserMemory.user_id == user_id, UserMemory.active.is_(True))
            .order_by(UserMemory.created_at.desc(), UserMemory.id.desc())
            .limit(limit)
        )
    ).scalars().all()
    return [
        {
            "id": row.id,
            "content": row.content,
            "source": row.source,
            "created_at": row.created_at.isoformat() if row.created_at else "",
            "protected": row.protected,
            "content_hash": row.content_hash,
            "active": row.active, "memory_key": row.memory_key, "supersedes_id": row.supersedes_id,
        }
        for row in rows
    ]


async def delete_memory(db: AsyncSession, user_id: int, memory_id: int) -> bool:
    memory = await db.scalar(select(UserMemory).where(UserMemory.id == memory_id, UserMemory.user_id == user_id).with_for_update())
    if memory is None:
        return False
    if memory.protected:
        await db.execute(delete(UserMemoryIndex).where(UserMemoryIndex.memory_id == memory_id))
    result = await db.execute(
        delete(UserMemory).where(
            UserMemory.id == memory_id,
            UserMemory.user_id == user_id,
        )
    )
    return bool(result.rowcount)


async def build_memory_context(db: AsyncSession, user_id: int) -> str:
    """拼成给模型的参考块;没有记忆时返回空串。"""
    rows = (
        await db.execute(
            select(UserMemory)
            .where(UserMemory.user_id == user_id, UserMemory.active.is_(True))
            .order_by(UserMemory.created_at.desc(), UserMemory.id.desc())
            .limit(MEMORY_CONTEXT_ITEMS)
        )
    ).scalars().all()
    if not rows:
        return ""

    lines: list[str] = []
    used = 0
    for row in rows:
        piece = f"- [记忆#{row.id}] {row.content}"
        if used + len(piece) > MEMORY_CONTEXT_CHARS:
            continue  # Never present a truncated record as complete evidence.
        lines.append(piece)
        used += len(piece)
    if not lines:
        return ""
    return "\n".join(reversed(lines))


async def maybe_remember_from_message(
    db: AsyncSession, user_id: int, message: str, *, enhanced=False
) -> str | None:
    """对话里说了"记住 …"就顺手存下来;返回记住的内容。"""
    import re
    replacement=re.match(r'^\s*替换记忆\s*#(\d{1,18})\s*[:：]\s*([\s\S]+)$',message)
    if replacement:
        try:
            record=await replace_memory(db,user_id,int(replacement[1]),replacement[2])
            return record.content
        except ValueError as error:
            from fastapi import HTTPException
            raise HTTPException(409,str(error)) from error
    content = extract_memory_command(message)
    if content is None:
        return None
    try:
        await remember(db, user_id, content, source="chat", protected=enhanced)
    except ValueError as error:
        from fastapi import HTTPException
        raise HTTPException(413 if len(content)>MAX_MEMORY_CHARS else 409, str(error)) from error
    return content


async def replace_memory(db,user_id,memory_id,content,base_hash=None):
    await db.scalar(select(User).where(User.userid==user_id).with_for_update())
    old=await db.scalar(select(UserMemory).where(UserMemory.id==memory_id,UserMemory.user_id==user_id).with_for_update())
    if old is None:raise ValueError('记忆不存在或无权更新')
    if base_hash and old.content_hash!=base_hash:raise ValueError('记忆已变化，请刷新后重试')
    if not old.active:
        child=await db.scalar(select(UserMemory).where(UserMemory.supersedes_id==old.id,UserMemory.user_id==user_id,UserMemory.active.is_(True)))
        if child and child.content==content:return child
        raise ValueError('该版本已失效，请更新当前有效版本')
    if old.content==content:return old
    old.protected=True
    new,_=await remember(db,user_id,content,source='manual',protected=True,memory_key=old.memory_key,supersedes_id=old.id)
    old.active,old.protected=False,True
    return new
