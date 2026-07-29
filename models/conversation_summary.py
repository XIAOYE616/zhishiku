from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, Text
from sqlalchemy.orm import Mapped, mapped_column

from models.user import Base


class ConversationSummary(Base):
    __tablename__ = "conversation_summary"

    # 一个会话只对应一份持续更新的摘要
    conversation_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("conversation.id"),
        primary_key=True
    )

    # 压缩后的历史对话内容
    content: Mapped[str] = mapped_column(
        Text,
        nullable=False
    )

    # 已经压缩到的最后一条消息 ID
    last_message_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        onupdate=datetime.now,
        nullable=False
    )