from fastapi import FastAPI

from app.core.config import settings

from app.users.router import auth_router, users_router

app = FastAPI(
    title=settings.app_name,
    version="0.1.0",
    description="基于 FastAPI 最佳实践与 Saleor 领域设计思想的迷你电商后端（Stage 1）",

)

@app.get("/health",tags=["health"],summary="健康检查")
def health_check()-> dict[str,str]:
    """用于确认服务进程存活的基础探针接口。"""
    return {"status":"ok","app":settings.app_name}

app.include_router(auth_router)

app.include_router(users_router)
