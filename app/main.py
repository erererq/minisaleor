# 🟩 [TEMPLATE] FastAPI 主应用初始化与 /health 探针为固定启动模板；
# 🟥 [HAND-WRITE] 底部 `app.include_router(...)` 需每新增一个业务模块就手动挂一行。

# 引入 FastAPI 核心应用类；删了整个 Web 服务根本创建不起来。
from fastapi import FastAPI

# 跨文件引入购物车域路由器（Stage 3A 新增 5 个购物车接口）。
from app.cart.router import cart_router

# 跨文件引入 app/core/config.py 的配置单例 settings，用来读取应用标题等全局参数。
from app.core.config import settings

# 跨文件引入商品域路由器（Stage 2 新增 5 个商品/SKU/库存接口）。
from app.products.router import products_router

# 跨文件引入用户模块拆分好的两个子路由器；删了下面 include_router 就挂不上路由，接口全 404。
from app.users.router import auth_router, users_router

# 【通用规则】全站唯一的 ASGI 入口实例；uvicorn `app.main:app` 找的就是这个变量名 app，
# 改名会导致启动失败。刚创建时内部路由表仅含内置文档路径（/docs、/openapi.json）。
app = FastAPI(
    # 从配置动态读取 Swagger /docs 页面顶部显示的项目名称：'Mini-Saleor API'。
    title=settings.app_name,
    # 标注当前 OpenAPI 接口版本号：'0.2.0'（进入 Stage 2 商品目录阶段）。
    version="0.2.0",
    # 【可选规范】Swagger /docs 标题下方的简介说明，方便团队成员或前端同学看懂服务用途。
    description="基于 FastAPI 最佳实践与 Saleor 领域设计思想的迷你电商后端（Stage 1 + 2）",
)


# 【通用规则】健康检查探针故意不连数据库、不做鉴权：哪怕数据库临时抖动，容器编排也能区分
# “进程活着但库挂了”还是“进程彻底死了”，避免误杀重启雪崩。
# 挂完此路由后，业务路由清单变为：['/health']。
@app.get("/health", tags=["health"], summary="健康检查")
def health_check() -> dict[str, str]:
    """用于确认服务进程存活的基础探针接口。"""
    # 实际返回 JSON 字典：{'status': 'ok', 'app': 'Mini-Saleor API'}。
    return {"status": "ok", "app": settings.app_name}


# 🟥 [HAND-WRITE] main.py 只当“总插线板”手动挂载各业务域路由；删了对应路由就会全部 404。
# Before -> After（返回 None）：挂载前业务路由只有 ['/health']；
# 挂载 auth_router 后，业务路由新增 ['/api/v1/auth/register', '/api/v1/auth/login']。
app.include_router(auth_router)
# Before -> After（返回 None）：挂载 users_router 后，业务路由再新增 ['/api/v1/users/me']。
app.include_router(users_router)
# Before -> After（返回 None）：挂载 Stage 2 商品路由器，新增 /api/v1/products 系列 5 个接口。
app.include_router(products_router)

# Before -> After（返回 None）：挂载 Stage 3A 购物车路由器，新增 /api/v1/cart 系列接口。
app.include_router(cart_router)


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# app: FastAPI(title='Mini-Saleor API', routes=[...]) -> 挂满全部接口的总路由路由器
# health_check() 返回值: {'status': 'ok', 'app': 'Mini-Saleor API'} -> 普通 dict
# app.include_router(...): 返回 None，往 app.routes 列表追加子路由 -> list.extend(...)
