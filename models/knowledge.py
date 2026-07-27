from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
from sqlalchemy.orm import Mapped, mapped_column

from models.user import Base


class KnowledgeDocument(Base):
    __tablename__ = "knowledge_document"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
        comment="文档编号"
    )

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("User.userid"),
        nullable=False,
        comment="所属用户ID"
    )

    filename: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="原始文件名"
    )

    file_path: Mapped[str] = mapped_column(
        String(500),
        nullable=False,
        comment="服务器保存路径"
    )

    file_type: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="文件类型，例如 pdf、docx、txt"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False,
        comment="上传时间"
    )


class KnowledgeChunk(Base):
    __tablename__ = "knowledge_chunk"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        autoincrement=True,
        comment="文本片段编号"
    )

    document_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("knowledge_document.id"),
        nullable=False,
        comment="所属文档ID"
    )

    content: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="切分后的文本内容"
    )

    chunk_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="在文档中的片段顺序"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False,
        comment="创建时间"
    )