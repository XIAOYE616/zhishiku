#BaseModel 是 Pydantic 提供的“数据检查模板
from pydantic import BaseModel


#它的作用是：FastAPI 自动接收前端 JSON，  BaseModel检查里面有没有 userid 和 password
class UserRegister(BaseModel):
    userid: int
    password: str
#登录数据检查
class UserLogin(BaseModel):
    userid: int
    password: str

