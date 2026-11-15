from datetime import datetime

from sqlalchemy import ForeignKey, JSON
from sqlalchemy.orm import mapped_column
from sqlalchemy.sql.sqltypes import String,Integer,DateTime,Text
from sqlalchemy.orm import  Mapped
from models.user import Base



class Conversation(Base):
    __tablename__ =  "conversation"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="对话编号"
    )           # 会话主键
    user_id: Mapped[int] = mapped_column(   # userid是User表里的  =  user_id是Conversation表里的
        Integer,
        ForeignKey("User.userid"),
        nullable=False,
        comment="所属用户ID"
    )       # 外键，关联 User.userid
    title : Mapped[str] = mapped_column(
        String(225),
        nullable=False,
        comment="对话标题"
    )          # 对话标题，例如“FastAPI 学习”
    created_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False,
        comment="创建时间"
    )
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now, nullable=False)


class Message(Base):
    __tablename__ = "message"

    id: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="具体消息编号"
    )# 消息自己的主键
    conversation_id : Mapped[int] = mapped_column(
        Integer,
        ForeignKey("conversation.id"),
        nullable=False,
        comment="对话编号"
    ) # 外键，关联 conversation.id
    role: Mapped[str] = mapped_column(
        String(20),
        nullable=False,
        comment="消息发送者"
    )# String(20)，只存 user 或 assistant
    content :Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment="完整消息内容"
    )# Text，保存完整消息内容
    sources_json: Mapped[list | None] = mapped_column(JSON, nullable=True)
    created_at : Mapped[datetime] = mapped_column(
        DateTime,
        default=datetime.now,
        nullable=False,
        comment="对话时间"
    )# DateTime，default=datetime.now
