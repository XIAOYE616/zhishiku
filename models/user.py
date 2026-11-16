from sqlalchemy.orm import mapped_column
from sqlalchemy.sql.sqltypes import String,Integer,BigInteger
from sqlalchemy.orm import DeclarativeBase, Mapped

class Base(DeclarativeBase):
    pass

class User(Base):
    __tablename__ = "User"
    rag_revision: Mapped[int] = mapped_column(BigInteger,nullable=False,default=0,server_default='0')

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
