from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text, UniqueConstraint
from sqlalchemy.orm import Mapped, mapped_column

from models.user import Base

#实体表
class KnowledgeEntity(Base):
    __tablename__ = "knowledge_entity"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    # 必须有，确保每个用户的知识图谱相互隔离
    user_id: Mapped[int] = mapped_column(Integer, nullable=False)

    # 例如：FastAPI、JWT、KnowledgeDocument
    name: Mapped[str] = mapped_column(String(100), nullable=False)

    # 归一化后的名字，用于合并 "FastAPI / fastapi / Fast API"
    normalized_name: Mapped[str | None] = mapped_column(
        String(100),
        nullable=True,
        index=True
    )

    # 例如：技术、模块、概念、文件、接口
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)

    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    mention_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
        comment="被提及次数，用于节点大小"
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False
    )


class KnowledgeEntityAlias(Base):
    """实体别名：同一个实体的其他写法。"""

    __tablename__ = "knowledge_entity_alias"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    entity_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_entity.id"),
        nullable=False,
        index=True
    )

    alias: Mapped[str] = mapped_column(String(100), nullable=False)

    __table_args__ = (
        UniqueConstraint("user_id", "alias", name="uq_kg_alias_user_alias"),
    )


class KnowledgeEntityDocument(Base):
    """实体出现在哪份资料的哪个文本块 —— 图谱和引用的连接点。"""

    __tablename__ = "knowledge_entity_document"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    user_id: Mapped[int] = mapped_column(Integer, nullable=False, index=True)

    entity_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_entity.id"),
        nullable=False,
        index=True
    )

    document_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_document.id"),
        nullable=False,
        index=True
    )

    chunk_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_chunk.id"),
        nullable=False,
        index=True
    )

    __table_args__ = (
        UniqueConstraint("entity_id", "chunk_id", name="uq_kg_entity_chunk"),
    )

#关系表
class KnowledgeRelation(Base):
    __tablename__ = "knowledge_relation"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)

    user_id: Mapped[int] = mapped_column(Integer, nullable=False)

    source_entity_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_entity.id"),
        nullable=False
    )

    target_entity_id: Mapped[int] = mapped_column(
        ForeignKey("knowledge_entity.id"),
        nullable=False
    )

    # 例如：依赖于、调用、属于、用于、关联
    relation_type: Mapped[str] = mapped_column(
        String(50),
        nullable=False
    )

    # 关系来自哪份资料、哪一个文本块，方便后续引用溯源
    document_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_document.id"),
        nullable=True
    )

    chunk_id: Mapped[int | None] = mapped_column(
        ForeignKey("knowledge_chunk.id"),
        nullable=True
    )

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False
    )