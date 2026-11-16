from datetime import datetime

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint, Index
from sqlalchemy.orm import Mapped, mapped_column

from models.user import Base


class UserMemory(Base):
    """用户明确要求"记住"的长期信息。

    只在用户说"记住…"或主动在界面添加时写入,不做自动记忆 ——
    自动抽取会把闲聊和过时信息一起塞进上下文,反而降低回答质量。
    """

    __tablename__ = "user_memory"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("User.userid"),
        nullable=False,
        index=True,
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="记忆内容,一句话为佳",
    )

    content_hash: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="内容哈希,用于去重",
    )

    source: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="chat",
        server_default="chat",
        comment="来源:chat 对话中说的 / manual 界面添加",
    )

    protected: Mapped[bool] = mapped_column(Boolean, nullable=False, default=False, server_default="0")
    active: Mapped[bool] = mapped_column(Boolean, nullable=False, default=True, server_default='1')
    supersedes_id: Mapped[int | None] = mapped_column(Integer, nullable=True)
    memory_key: Mapped[str | None] = mapped_column(String(100), nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("user_id", "content_hash", name="uq_user_memory_user_hash"),
        Index("ix_memory_user_protected", "user_id", "protected"),
    )


class UserMemoryIndex(Base):
    """Durable indexing intent; the original text remains in user_memory."""
    __tablename__ = "user_memory_index"
    memory_id: Mapped[int] = mapped_column(Integer, ForeignKey("user_memory.id", ondelete="CASCADE"), primary_key=True)
    content_hash: Mapped[str] = mapped_column(String(64), nullable=False)
    status: Mapped[str] = mapped_column(String(20), nullable=False, default="queued", server_default="queued")
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default="0")
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    representation: Mapped[str | None] = mapped_column(String(20), nullable=True)
