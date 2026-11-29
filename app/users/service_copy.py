from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.security import hash_password, verify_password
from app.users.models import User

from app.users.schemas import UserRegister

class EmailAlreadyExistsRrror(Exception):
    """当注册邮箱已被占用时抛出的业务异常。"""

def get_user_by_email(db:Session, email:str)->User|None:
     """按规范化后的小写邮箱查询用户。"""
     stmt=select(User).where(User.email==email.strip().lower())

     return db.scalar(stmt)

def get_user_by_id(db:Session,user_id:int)->User|None:
    """按主键 ID 查询用户。"""
    return db.get(User,user_id)

def create_user(db:Session,payload:UserRegister)->User:
    """创建新用户并持久化到数据库。
    
    为什么把这段逻辑放在 service.py 而不是 router.py？
    因为业务逻辑不应与 HTTP 请求/响应强耦合：以后无论是 CLI 脚本、测试还是异步任务，
    都可以直接调用 create_user，而不需要伪造 HTTP 请求。
    """
    normalized_email = payload.email.strip().lower()
    if get_user_by_email(db,normalized_email) is not None:
        raise EmailAlreadyExistsRrror("邮箱已经被注册")

    user = User(
        email=normalized_email,
        full_name=payload.full_name.strip(),
        hashed_password=hash_password(payload.password.strip()),

    )
    db.add(user)
    db.commit()
    db.refresh(user)
    return user

def authenticate_user(db:Session,email:str,password:str)->User|None:
    """校验邮箱和密码，验证通过返回 User 对象，否则返回 None。"""
    user=get_user_by_email(db,email)
    if user is None:
        return None

    if not verify_password(password,user.hashed_password):
        return None

    return user