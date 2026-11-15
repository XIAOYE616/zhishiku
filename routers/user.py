
from sqlalchemy.ext.asyncio import AsyncSession
from utils.jwt import create_access_token
from config.database import get_db
from schemas.user import UserRegister, UserLogin
from fastapi import APIRouter, Depends, HTTPException
from crud.user import get_user_by_userid, create_user, user_login

from dependencies.auth import get_current_user
from models.user import User
from sqlalchemy.exc import IntegrityError


router = APIRouter(prefix="/api/user", tags=["users"])
@router.post("/register")
async def register(
#请 FastAPI 从请求体 JSON 中取数据，
#按照 UserRegister 的规则检查，
#创建一个 UserRegister 对象，
#并把它命名为 data，传进 register() 函数。
# 类似于  id :  int  前面是定义的名字 后面是定义的类型
    data: UserRegister,   # UserRegister帮我检查前端的数据 是否正确
    db: AsyncSession = Depends(get_db)
):#查 userid -> 已存在则 400 -> 不存在则 create_user -> 返回结果
  user = await get_user_by_userid(db, data.userid)

  if user is None:
      try:
          new_user = await create_user(db, data.userid, data.password)
      except IntegrityError as error:
          await db.rollback()
          raise HTTPException(400, "账号已注册") from error
      return {
          "message": "注册成功",
          "userid": new_user.userid
      }
  else:
      raise HTTPException(
          status_code=400,
          detail="账号已注册"
      )


@router.post("/login")
async def login(
        data: UserLogin,
        db: AsyncSession = Depends(get_db)
):
    login_user = await user_login(db, data.userid, data.password)
    if not login_user:
        raise HTTPException(status_code=401, detail="账户或密码错误")
    access_token = create_access_token( {"sub" : str(login_user.userid) } )  #sub 代表当前登录用户
    return {
        "message": "登录成功",
        "access_token": access_token,
        "token_type": "bearer"  #这个 Token 的使用方式是 Bearer Token  bearer谁拿着这张令牌，谁就能使用它
    }


@router.get("/me")
async def get_my_info(
    current_user: User = Depends(get_current_user)
):
    return {
        "message": "获取当前用户成功",
        "userid": current_user.userid
    }

