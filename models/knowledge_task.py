from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models.user import Base


class KnowledgeTask(Base):
    __tablename__ = "knowledge_task"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        nullable=False
    )

    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_document.id"),
        nullable=True
    )

    # queued、processing、completed、failed
    status: Mapped[str] = mapped_column(
        String(20),
        default="queued",
        nullable=False
    )

    # 当前处理阶段
    # parsing、embedding、graph、saving
    stage: Mapped[str] = mapped_column(
        String(30),
        default="queued",
        nullable=False
    )

    progress: Mapped[int] = mapped_column(
        Integer,
        default=0,
        nullable=False
    )

    error_message: Mapped[str | None] = mapped_column(
        Text,
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False
    )

    updated_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        onupdate=datetime.now,
        nullable=False
    )
    lease_token: Mapped[str | None] = mapped_column(String(64), nullable=True)
    heartbeat_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, nullable=False, default=0, server_default='0')
    checkpoint_json: Mapped[str | None] = mapped_column(Text, nullable=True)
