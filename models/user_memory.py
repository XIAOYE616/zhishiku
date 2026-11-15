from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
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

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False,
    )

    __table_args__ = (
        UniqueConstraint("user_id", "content_hash", name="uq_user_memory_user_hash"),
    )
