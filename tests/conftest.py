# 🟩 [TEMPLATE] 本文件是行业通用的 FastAPI + Pytest 标准测试夹具模板（对照官方模板）。
# 提供 4 个可自由组合的标准夹具：db_session、client、user_token_headers、admin_token_headers。

# 【可选规范】引入 Generator 标注夹具 yield 返回类型；删了不报错，但少了类型提示。
from collections.abc import Generator

# 引入 pytest 框架（提供 @pytest.fixture 生命周期管理）；删了夹具装饰器直接报 NameError。
import pytest

# 引入内存 HTTP 测试客户端，不用真启动 uvicorn 就能测完整路由链路；删了无法发请求。
from fastapi.testclient import TestClient

# 引入 SQLAlchemy 引擎与会话工厂，专门搭建测试专用的隔离内存数据库。
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# 【仅此特例】引入 StaticPool 强制内存 SQLite 复用同一块内存（删了必报 no such table）。
from sqlalchemy.pool import StaticPool

# 跨文件引入正式库的 Base（建/删表）、get_db（将被替换）、JWT 签发器与主应用 app。
from app.core.database import Base, get_db
from app.core.security import create_access_token
from app.main import app

# 跨文件引入用户注册契约与纯业务函数，供下面的登录态夹具直接造测试账号。
from app.users.schemas import UserRegister
from app.users.service import create_user

# 【通用规则】测试绝不能读写本地开发库 mini_saleor.db，否则第二次跑会因“邮箱已存在”全挂。
# 用 "sqlite://" 跑纯内存数据库（测完即焚）：print(TEST_DATABASE_URL) -> 'sqlite://'。
TEST_DATABASE_URL = "sqlite://"

# 创建测试专用内存引擎；绝不能直接导入正式库的 engine，否则测试数据会写进开发库。
test_engine = create_engine(
    TEST_DATABASE_URL,
    # 【仅此特例】允许 TestClient 多线程共享 SQLite 连接；换 PostgreSQL 不用它。
    connect_args={"check_same_thread": False},
    # 类比“用铁链锁住的阅后即焚黑板”：不加 StaticPool，每次连内存库都会变成全新空库！
    # 【仅此特例】测试内存库必须加 StaticPool，上线用 PostgreSQL 时不需要它。
    poolclass=StaticPool,
)

# 创建测试专用会话工厂，参数与正式库保持一致，避免测出“假通过”。
TestingSessionLocal = sessionmaker(
    bind=test_engine,
    # 与正式库一致：关闭自动提交，真实还原事务行为。
    autocommit=False,
    # 与正式库一致：关闭自动刷新。
    autoflush=False,
)


# 标准夹具 1/4（通用写法）：负责每条用例“建空表 -> 交出 db_session -> 关会话 -> 删全部表”。
# 【框架语法糖】以后任何测试想直接查/改数据库，只需在函数参数里写 `db_session: Session` 即可！
@pytest.fixture
def db_session() -> Generator[Session, None, None]:
    """为每条测试用例提供全新隔离的内存数据库会话。"""
    # Before -> After：执行前内存库表为 []；执行后变为 ['users', 'products', 'product_variants']。
    Base.metadata.create_all(bind=test_engine)
    # 开一个本次测试专用的内存数据库会话：print(session) -> <Session bind='sqlite://'>。
    session = TestingSessionLocal()
    try:
        # 把 session 交给测试函数、client、以及下面的 token 夹具共同使用。
        yield session
    finally:
        # 谁创建谁负责关闭：会话由本夹具创建，因此在这里统一 close() 释放连接。
        session.close()
        # Before -> After：销毁全部测试表变回 []，保证下一条用例从零开始绝不串味。
        Base.metadata.drop_all(bind=test_engine)


# 标准夹具 2/4（通用写法）：依赖上面的 db_session，把 get_db 替换掉并返回 TestClient。
@pytest.fixture
def client(db_session: Session) -> Generator[TestClient, None, None]:
    """提供已注入测试数据库的 FastAPI 测试客户端。"""

    # 类比“电影替身演员”：在测试期间让路由里的 Depends(get_db) 统一借用外层的 db_session。
    def override_get_db() -> Generator[Session, None, None]:
        # 注意这里不写 close()：因为会话是外层 db_session 夹具创建的，由它统一收尾，
        # 如果每次请求完都关掉，同一条测试里连发第 2 个请求时连接就失效了。
        yield db_session

    # Before -> After：{} -> {get_db: override_get_db}；删了测试请求会直接写入开发库！
    app.dependency_overrides[get_db] = override_get_db
    # 启动 TestClient（自动触发应用生命周期事件）并交给测试函数发 HTTP 请求。
    with TestClient(app) as test_client:
        yield test_client
    # 测试结束务必清空覆盖字典变回 {}，防止影响其他不走此夹具的测试。
    app.dependency_overrides.clear()


# 标准夹具 3/4（对标官方模板 normal_user_token_headers）：直接给你一个已登录普通买家请求头。
# 【框架语法糖】任何测试需要普通用户登录态，只需在参数里写 `user_token_headers: dict[str, str]`。
@pytest.fixture
def user_token_headers(db_session: Session) -> dict[str, str]:
    """在测试库创建普通买家账号，并返回可直接放进 headers= 的 Bearer 鉴权头。"""
    # 直接调 service.py:create_user 落库，不绕弯路。
    user = create_user(
        db_session,
        UserRegister(
            email="user@example.com",
            password="secret123",
            full_name="Normal User",
        ),
    )
    # 直接用 security.py 签发真实 JWT，确保后续经得起 get_current_user 验签。
    token = create_access_token(subject=str(user.id))
    # print(return) -> {'Authorization': 'Bearer eyJhbGciOi...'}（普通 dict）。
    return {"Authorization": f"Bearer {token}"}


# 标准夹具 4/4（对标官方模板 superuser_token_headers）：直接给你一个已登录管理员请求头。
# 【框架语法糖】任何后台接口测试只需在参数里写 `admin_token_headers: dict[str, str]` 即可。
@pytest.fixture
def admin_token_headers(db_session: Session) -> dict[str, str]:
    """在测试库创建管理员账号，并返回可直接放进 headers= 的 Bearer 鉴权头。"""
    user = create_user(
        db_session,
        UserRegister(
            email="admin@example.com",
            password="secret123",
            full_name="Admin User",
        ),
    )
    # 测试内部把管理员开关翻成 True 并提交（真实注册接口绝不放开此字段）。
    user.is_admin = True
    db_session.commit()
    token = create_access_token(subject=str(user.id))
    return {"Authorization": f"Bearer {token}"}


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# db_session: <Session bind='sqlite://'> -> 每条用例独享的干净内存库会话
# client: TestClient(app) -> 绑定了内存库的内存 HTTP 客户端
# user_token_headers: {'Authorization': 'Bearer eyJ...'} -> 普通买家请求头 dict
# admin_token_headers: {'Authorization': 'Bearer eyJ...'} -> 管理员请求头 dict
