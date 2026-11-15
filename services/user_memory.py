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

from models.user_memory import UserMemory
from models.user import User

MEMORY_MAX_ITEMS = int(os.getenv("MEMORY_MAX_ITEMS", "100"))
MEMORY_CONTEXT_ITEMS = int(os.getenv("MEMORY_CONTEXT_ITEMS", "12"))
MEMORY_CONTEXT_CHARS = int(os.getenv("MEMORY_CONTEXT_CHARS", "1500"))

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
    text = _normalize(message)
    if not text:
        return None
    for prefix in COMMAND_PREFIXES:
        if not text.startswith(prefix):
            continue
        rest = text[len(prefix):].lstrip(" :：,，、").strip()
        if len(rest) < 4:
            return None
        if rest.startswith(COMMAND_REJECT):
            return None
        return rest[:500]
    return None


async def remember(
    db: AsyncSession,
    user_id: int,
    content: str,
    source: str = "chat",
) -> tuple[UserMemory, bool]:
    """写入一条记忆。返回 (记录, 是否新建)。"""
    text = _normalize(content)[:500]
    if not text:
        raise ValueError("记忆内容不能为空")

    digest = _hash(text)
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
        return existing, False

    memory = UserMemory(
        user_id=user_id,
        content=text,
        content_hash=digest,
        source=(source or "chat")[:20],
    )
    db.add(memory)
    await db.flush()
    await _trim(db, user_id)
    return memory, True


async def _trim(db: AsyncSession, user_id: int) -> None:
    """只保留最近的 N 条,超出部分删掉最旧的。"""
    if MEMORY_MAX_ITEMS <= 0:
        return
    rows = (
        await db.execute(
            select(UserMemory.id)
            .where(UserMemory.user_id == user_id)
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
            .where(UserMemory.user_id == user_id)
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
        }
        for row in rows
    ]


async def delete_memory(db: AsyncSession, user_id: int, memory_id: int) -> bool:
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
            select(UserMemory.content)
            .where(UserMemory.user_id == user_id)
            .order_by(UserMemory.created_at.desc(), UserMemory.id.desc())
            .limit(MEMORY_CONTEXT_ITEMS)
        )
    ).scalars().all()
    if not rows:
        return ""

    lines: list[str] = []
    used = 0
    for content in rows:
        piece = f"- {content[:200]}"
        if used + len(piece) > MEMORY_CONTEXT_CHARS:
            break
        lines.append(piece)
        used += len(piece)
    if not lines:
        return ""
    return "\n".join(reversed(lines))


async def maybe_remember_from_message(
    db: AsyncSession, user_id: int, message: str
) -> str | None:
    """对话里说了"记住 …"就顺手存下来;返回记住的内容。"""
    content = extract_memory_command(message)
    if content is None:
        return None
    try:
        await remember(db, user_id, content, source="chat")
    except ValueError:
        return None
    return content
