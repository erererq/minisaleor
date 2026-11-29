from datetime import UTC,datetime,timedelta
import jwt
from pwdlib import PasswordHash
from app.core.config import settings

# import sys
# print(sys.path)

password_hash=PasswordHash.recommended()

def hash_password(password:str)->str:
    return password_hash.hash(password)

def verify_password(password:str):

    return password_hash.verify(password=password)

def create_access_token(subject:str|int,expire_delta:timedelta|None=None)->str:
    expire=datetime.now(UTC)+(
        expire_delta 
        if expire_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )

    payload={
        "sub":str(subject),
        "exp":expire
    }

    return jwt.encode(payload,settings.secret_key,algorithm=settings.jwt_algorithm)

def decode_access_token(token:str)->str|None:
    """解析并验证 JWT 令牌；签名错误或已过期时返回 None。"""
    try:
        payload=jwt.decode(
            jwt=token,
            key=settings.secret_key,
            algorithms=[settings.jwt_algorithm]
            )
    except jwt.InvalidTokenError:
        return None

    subject=payload.get("sub")
    return subject if isinstance(subject,str) else None
    
    