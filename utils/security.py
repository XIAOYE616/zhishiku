#导入加密模块
from passlib.context import CryptContext

#定义加密
encrypt = CryptContext(
    schemes=["bcrypt"], #使用 bcrypt 算法加密
    deprecated="auto"   # 自动处理过时算法
)

#加密密码
def hash_password(password: str) -> str:
    return   encrypt.hash(password)  #调用之前配置好的 encrypt，用 bcrypt 算法把密码加密

#验证密码  返回bool型
def verify_password(
    user_password: str, # 用户输入的明文密码
    hashed_password: str  # 数据库里存的哈希串
) -> bool: #返回bool型 true or false
    return encrypt.verify(
        user_password,
        hashed_password
    )