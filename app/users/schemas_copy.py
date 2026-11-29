from datetime import datetime

from pydantic import BaseModel, ConfigDict, EmailStr,Field

class UserRegister(BaseModel):
    """注册接口的入参校验模型（Schema）。"""
    email:EmailStr
    password:str=Field(min_length=6,max_length=128)
    full_name:str=Field(default="",max_length=100)

class UserRead(BaseModel):
    """对外返回的用户信息模型：故意不包含 hashed_password，防止敏感字段泄露。"""
    model_config=ConfigDict(from_attributes=True)
    id:int
    email:EmailStr
    full_name:str
    is_active:bool
    is_admin:bool
    created_at:datetime

class TokenResponse(BaseModel):
    """登录成功返回的 JWT 令牌结构。"""
    access_token:str
    token_type:str='bearer'
