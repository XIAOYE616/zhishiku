#BaseModel 是 Pydantic 提供的“数据检查模板
from pydantic import BaseModel, Field, field_validator


#它的作用是：FastAPI 自动接收前端 JSON，  BaseModel检查里面有没有 userid 和 password
class UserRegister(BaseModel):
    userid: int = Field(ge=1, le=2147483647)
    password: str = Field(min_length=1, max_length=72)

    @field_validator("password")
    @classmethod
    def bcrypt_length(cls, value):
        if len(value.encode("utf-8")) > 72:
            raise ValueError("密码 UTF-8 编码不能超过 72 字节")
        return value
#登录数据检查
class UserLogin(UserRegister):
    pass

