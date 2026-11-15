import os
from datetime import datetime, timedelta, timezone

from dotenv import load_dotenv
from jose import JWTError, jwt

load_dotenv()

SECRET_KEY = os.getenv("JWT_SECRET_KEY")
if not SECRET_KEY:
    raise RuntimeError("没有读取到 JWT_SECRET_KEY，请检查 .env 配置")
ALGORITHM = "HS256"                 #生成和验证 Token 使用的算法
ACCESS_TOKEN_EXPIRE_MINUTES = 60    #Token 60 分钟后失效，用户要重新登录。

#生成token
def create_access_token(data : dict) -> str:
    payload = data.copy()

    expire_time = datetime.now(timezone.utc) + timedelta(
        minutes=ACCESS_TOKEN_EXPIRE_MINUTES
    )
    payload["exp"] = expire_time #这个 Token 到 expire_time 就过期

    return jwt.encode(
        payload,
        SECRET_KEY,
        algorithm=ALGORITHM  #指定签名算法
    )

#验证token
def decode_access_token(token: str) -> int | None:
    try:
        payload = jwt.decode(
            token,
            SECRET_KEY,
            algorithms=[ALGORITHM]
        )

        userid = payload.get("sub")

        if not isinstance(userid, str) or not userid.isascii() or not userid.isdecimal():
            return None
        value = int(userid)
        return value if 1 <= value <= 2147483647 else None

    except (JWTError, ValueError, TypeError):
        return None
