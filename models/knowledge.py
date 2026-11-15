from datetime import datetime

from sqlalchemy.orm import Mapped, mapped_column

from models.user import Base
from sqlalchemy import (
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint
)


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

    content_hash: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="原始文件 SHA-256 哈希值"
    )

    source_kind: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        default="file",
        server_default="file",
        comment="资料类型：file 文件 / chat 聊天记录 / note 笔记"
    )

    collection_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("knowledge_collection.id"),
        nullable=True,
        comment="所属集合（文件夹），为空表示未分类"
    )

    meta_json: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="来源附加信息（会话标题、时间范围、轮数等）JSON 文本"
    )

    __table_args__ = (
        UniqueConstraint(
            "user_id",
            "content_hash",
            name="uq_knowledge_document_user_hash"
        ),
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

    heading_path: Mapped[str | None] = mapped_column(
        String(255),
        nullable=True,
        comment="章节路径，例如「安装 › Windows › 常见问题」"
    )

    page_no: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="所在页码（PDF 等分页文档）"
    )

    token_count: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="估算 Token 数，用于预算与展示"
    )

    char_start: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="在原文中的起始字符偏移，用于跳转定位"
    )

    char_end: Mapped[int | None] = mapped_column(
        Integer,
        nullable=True,
        comment="在原文中的结束字符偏移"
    )


class KnowledgeCollection(Base):
    """知识库集合（相当于文件夹），用于给资料分类。"""

    __tablename__ = "knowledge_collection"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("User.userid"),
        nullable=False,
        index=True
    )

    name: Mapped[str] = mapped_column(String(80), nullable=False)

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False
    )

    __table_args__ = (
        UniqueConstraint("user_id", "name", name="uq_knowledge_collection_user_name"),
    )


class DocumentTag(Base):
    """资料标签，一篇资料可以有多个标签。"""

    __tablename__ = "knowledge_document_tag"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)

    document_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("knowledge_document.id"),
        nullable=False,
        index=True
    )

    tag: Mapped[str] = mapped_column(String(40), nullable=False)

    __table_args__ = (
        UniqueConstraint("document_id", "tag", name="uq_knowledge_tag_document_tag"),
    )
