from typing import Annotated

from fastapi import Depends, HTTPException, status
from fastapi.security import OAuth2PasswordBearer
from sqlalchemy.orm import Session

from app.core.database import get_db
from app.core.security import decode_access_token
from app.users.models import User
from app.users.service import get_user_by_id

oauth2_schema = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")

def get_current_user(
    token:Annotated[str,Depends(oauth2_schema)],
    db:Annotated[Session,Depends(get_db)]
)->User:
    credentials_exception=HTTPException(
        status_code=status.HTTP_401_UNAUTHORIZED,
        detail="无法验证登陆凭证",
        headers={"WWW-Authenticate":"Bearer"},
    )

    subject=decode_access_token(token)

    if subject is None:
        raise credentials_exception

    try:
        user_id=int(subject)
    except ValueError as exc:
        raise credentials_exception from exc

    user=get_user_by_id(db,user_id)

    if user is None or not user.is_active:
        raise credentials_exception

    return user


def get_current_admin(
    current_user:Annotated[User,Depends(get_current_user)]
)->User:
    if not current_user.is_admin:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )

    return current_user    