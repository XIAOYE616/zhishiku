from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Integer, String, Text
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

    # 例如：技术、模块、概念、文件、接口
    entity_type: Mapped[str] = mapped_column(String(50), nullable=False)

    description: Mapped[str | None] = mapped_column(Text, nullable=True)

    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False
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