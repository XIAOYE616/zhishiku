"""Account-owned pages; editor JSON is the canonical editable document."""
from datetime import datetime
from sqlalchemy import JSON, Boolean, DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column
from models.user import Base
from sqlalchemy.dialects.mysql import LONGTEXT


class NotePage(Base):
    __tablename__ = "note_page"
    id: Mapped[str] = mapped_column(String(36), primary_key=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("User.userid"), index=True)
    parent_id: Mapped[str | None] = mapped_column(ForeignKey("note_page.id"), nullable=True, index=True)
    title: Mapped[str] = mapped_column(String(255), default="无标题")
    sort_order: Mapped[int] = mapped_column(Integer, default=0)
    is_favorite: Mapped[bool] = mapped_column(Boolean, default=False)
    body_json: Mapped[dict] = mapped_column(JSON)
    body_text: Mapped[str] = mapped_column(Text().with_variant(LONGTEXT(), "mysql"), default="")
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    archived_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    archive_group: Mapped[str | None] = mapped_column(String(36), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)


class NoteRevision(Base):
    __tablename__ = "note_revision"
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("note_page.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    title: Mapped[str] = mapped_column(String(255))
    body_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
    __table_args__ = (UniqueConstraint("page_id", "revision", name="uq_note_revision"),)


class NoteChunk(Base):
    __tablename__ = "note_chunk"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    page_id: Mapped[str] = mapped_column(ForeignKey("note_page.id"), index=True)
    block_id: Mapped[str] = mapped_column(String(36))
    page_revision: Mapped[int] = mapped_column(Integer)
    chunk_index: Mapped[int] = mapped_column(Integer)
    content: Mapped[str] = mapped_column(Text)


class NoteIndexState(Base):
    __tablename__ = "note_index_state"
    page_id: Mapped[str] = mapped_column(ForeignKey("note_page.id"), primary_key=True)
    requested_revision: Mapped[int] = mapped_column(Integer)
    indexed_revision: Mapped[int | None] = mapped_column(Integer, nullable=True)
    status: Mapped[str] = mapped_column(String(20), default="queued")
    error: Mapped[str | None] = mapped_column(String(300), nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    dispatched_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
