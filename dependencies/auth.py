from fastapi import Depends, HTTPException
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.ext.asyncio import AsyncSession

from config.database import get_db
from crud.user import get_user_by_userid
from models.user import User
from utils.jwt import decode_access_token

#它只负责从请求头中取出token
oauth2_scheme = OAuth2PasswordBearer(
    tokenUrl="/api/user/login"
)

#验证当前用户的token
async def get_current_user(
    token: str = Depends(oauth2_scheme),
    db: AsyncSession = Depends(get_db)
) -> User:
    userid = decode_access_token(token)

    if userid is None:
        raise HTTPException(
            status_code=401,
            detail="登录已失效，请重新登录"
        )

    user = await get_user_by_userid(
        db,
        userid
    )

    if user is None:
        raise HTTPException(
            status_code=401,
            detail="用户不存在"
        )

    return user