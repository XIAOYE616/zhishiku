from sqlalchemy.orm import mapped_column
from sqlalchemy.sql.sqltypes import String,Integer
from sqlalchemy.orm import DeclarativeBase, Mapped

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "User"

    userid: Mapped[int] = mapped_column(
        Integer,
        primary_key=True,
        comment="用户登录名"
    )
    password: Mapped[str] = mapped_column(
        String(255),
        nullable=False,
        comment="密码"
    )