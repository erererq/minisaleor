from collections.abc import Generator
from sqlalchemy import create_engine
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker
from app.core.config import settings

class Base(DeclarativeBase):
    """所有 SQLAlchemy ORM 数据模型的统一基类。"""
    pass

connect_args={"check_same_thread":False} if settings.database_url.startswith("sqlite") else {}
engine = create_engine(
    settings.database_url,
    connect_args=connect_args,
    echo=True)

SessionLocal=sessionmaker(
    bind=engine,
    autocommit=False,
    autoflush=False
)

def get_db()->Generator[Session,None,None]:
    """FastAPI 依赖注入：为每个 HTTP 请求分配独立数据库会话，并在请求结束时关闭。"""
    db=SessionLocal()
    try:
        yield db
    finally:
        db.close()