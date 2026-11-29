from typing import Annotated

from fastapi import APIRouter,Depends,HTTPException,status

from fastapi.security import OAuth2PasswordRequestForm

from sqlalchemy.orm import Session

from app.core.database import get_db

from app.core.security import create_access_token

from app.users.deps import get_current_user

from app.users.models import User

from app.users.schemas import TokenResponse, UserRead,UserRegister

from app.users.service import EmailAlreadyExistsError,authenticate_user,create_user

auth_router = APIRouter(prefix="/api/v1/auth",tags=["auth"])

users_router = APIRouter(prefix="/api/v1/users",tags=["users"])

@auth_router.post(
    "/register",
    response_model=UserRead,
    status_code=status.HTTP_201_CREATED,
    summary="用户注册"
)

def register(
    payload:UserRegister,
    db:Annotated[Session,Depends(get_db)],
)->User:
    """注册新用户，返回脱敏后的用户信息（不含密码哈希）。"""
    try:
        return create_user(db,payload)
    except EmailAlreadyExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc



@auth_router.post(
    "/login",
    response_model=TokenResponse,
    summary="用户登录换取JWT",
)
def login(
    form_data:Annotated[OAuth2PasswordRequestForm,Depends()],
    db:Annotated[Session,Depends(get_db)]
)->TokenResponse:
    """使用 OAuth2 表单登录（Swagger /docs 里的 username 字段请填写注册邮箱）。"""
    user = authenticate_user(db,email=form_data.username,password=form_data.password)

    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="邮箱或密码错误",
            headers={"WWW-Authenticate": "Bearer"},
        )

    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="用户已被禁用"
        )

    access_token = create_access_token(subject=str(user.id))

    return TokenResponse(access_token=access_token)

@users_router.get(
    "/me",
    response_model=UserRead,
    summary="获取当前登录用户的信息"
)
def read_current_user(
    current_user:Annotated[User,Depends(get_current_user)]
)->User:
    """受保护接口示例：通过 Depends(get_current_user) 自动校验 JWT 并注入当前用户。"""
    return current_user