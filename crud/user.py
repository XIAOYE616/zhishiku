

from secrets import compare_digest

from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from models.user import User
from utils.security import hash_password, verify_password
from starlette.concurrency import run_in_threadpool


#查询  User表里有没有用户id
async def get_user_by_userid(db:AsyncSession,userid:int):
    stmt= select(User).where(User.userid == userid)
    result= await db.execute(stmt)
    return result.scalar_one_or_none()

#创建用户
async def create_user(db: AsyncSession,userid: int,password: str):
    new_user = User(
    #左边是表里的名字  右边是接收的名字
        userid=userid,
        password=await run_in_threadpool(hash_password, password)
    )

    db.add(new_user)
    await db.commit()
    await db.refresh(new_user)
    return new_user
#登录
async def user_login(db: AsyncSession,userid:int, password:str):
    user = await get_user_by_userid(db,userid)
    if user is None:
        return None

    if user.password.startswith("$2"):
        try:
            valid = await run_in_threadpool(verify_password, password, user.password)
        except (ValueError, TypeError):
            return None
        if not valid:
            return None
    else:
        # 兼容学习阶段遗留的明文密码，并在首次成功登录时自动升级。
        if not compare_digest(password.encode("utf-8"), user.password.encode("utf-8")):
            return None
        user.password = await run_in_threadpool(hash_password, password)
        await db.commit()
        await db.refresh(user)

    return user






