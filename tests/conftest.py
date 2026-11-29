# 🟩 [TEMPLATE] 本文件是内存 SQLite 测试夹具固定模板，理解替身覆盖原理后跨项目直接复用即可。

# 【可选规范】引入 Generator 标注夹具 yield 返回类型；删了不报错，但测试函数参数少了提示。
from collections.abc import Generator

# 引入 pytest 框架（提供 @pytest.fixture 生命周期管理）；删了夹具装饰器直接报 NameError。
import pytest

# 引入内存 HTTP 测试客户端，不用真启动 uvicorn 就能测完整路由与中间件链路；删了无法发请求。
from fastapi.testclient import TestClient

# 引入 SQLAlchemy 引擎和会话工厂，专门用来搭建测试专用的隔离内存数据库。
from sqlalchemy import create_engine
from sqlalchemy.orm import Session, sessionmaker

# 【仅此特例】引入 StaticPool 强制内存 SQLite 复用同一块内存（见下方类比，删了必报表不存在）。
from sqlalchemy.pool import StaticPool

# 跨文件引入正式库的 Base（用于建/删测试表）和 get_db（将被测试替身覆盖）以及主应用 app。
from app.core.database import Base, get_db
from app.main import app

# 【通用规则】测试绝不能读写本地开发库 mini_saleor.db，否则第二次跑测试会因为“邮箱已存在”全军覆没。
# 用 "sqlite://" 跑纯内存数据库（不写磁盘，测完即焚）：print(TEST_DATABASE_URL) -> 'sqlite://'。
TEST_DATABASE_URL = "sqlite://"

# 创建测试专用的内存库引擎；绝不能直接导入正式库的 engine，否则测试数据会写进开发库。
# print(test_engine) -> Engine(sqlite://)（内存里的临时拨号器）。
test_engine = create_engine(
    # 指向内存 SQLite。
    TEST_DATABASE_URL,
    # 【仅此特例】见 app/core/database.py 解释：允许 TestClient 多线程共享 SQLite 连接。
    connect_args={"check_same_thread": False},
    # 类比“一块用铁链锁住的阅后即焚黑板”：普通内存 SQLite 每开一个新连接就像新买了一块白板，
    # 刚用连接 A 建完 users 表，接口用连接 B 去查直接报 OperationalError: no such table: users！
    # 【仅此特例】测试内存库必须加 StaticPool 强制所有连接共用同一块内存，上线 PostgreSQL 不用它。
    poolclass=StaticPool,
)
# 创建测试专用会话工厂，替代正式的 SessionLocal；参数与正式库保持一致，避免测出“假通过”。
TestingSessionLocal = sessionmaker(
    # 绑定到上面建好的内存测试引擎。
    bind=test_engine,
    # 与正式库一致：关闭自动提交，真实还原事务行为。
    autocommit=False,
    # 与正式库一致：关闭自动刷新。
    autoflush=False,
)


# 【框架语法糖】@pytest.fixture + 参数名自动注入：
# 只要 tests/test_*.py 里的测试函数参数写上 `client`，pytest 就会在每条测试前先跑完 yield 前的建表，
# 跑完测试后再回来执行 yield 后的清理代码。
@pytest.fixture
def client() -> Generator[TestClient, None, None]:
    """每条用例开始前建表、注入测试库依赖，结束后清理表结构，保证用例间零污染。"""
    # Before -> After（返回 None）：执行前内存库表为 []；执行后变为 ['users']（0 行干净空表）。
    # 为什么测试用 create_all 而开发用 Alembic？因为内存库每次都是全新空库，直接建表最快。
    Base.metadata.create_all(bind=test_engine)

    # 定义替代版 get_db，在测试期间顶替 app/core/database.py:get_db。
    def override_get_db() -> Generator[Session, None, None]:
        # 从测试会话工厂开一个内存库 Session：print(db) -> <Session bind='sqlite://'>。
        db = TestingSessionLocal()
        try:
            # 交给被测接口使用。
            yield db
        finally:
            # 单次请求结束后安全关闭测试会话。
            db.close()

    # 类比“电影替身演员”：不用改业务代码，让 FastAPI 在测试期间把 get_db 悄悄换成内存库版本；
    # Before -> After：执行前 app.dependency_overrides 为 {}；执行后变为 {get_db: override_get_db}。
    # 【框架语法糖】删了这行，所有测试请求都会直接往真实开发库写脏数据！
    app.dependency_overrides[get_db] = override_get_db
    # 用 with 启动 TestClient，能正常触发生命周期事件并返回内存 HTTP 客户端。
    with TestClient(app) as test_client:
        # 暂停并把 test_client 交给具体的 test_* 用例运行；用例一结束立刻继续往下清理。
        yield test_client
    # 【通用规则】Before -> After：执行后 app.dependency_overrides 变回 {}，不污染其他测试。
    app.dependency_overrides.clear()
    # Before -> After（返回 None）：执行后内存库表从 ['users'] 销毁变回 []，下条用例全新开始。
    Base.metadata.drop_all(bind=test_engine)


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# TEST_DATABASE_URL: 'sqlite://' -> 纯内存零落盘库地址 str
# test_engine: Engine(sqlite://) + StaticPool -> 铁链锁住的共享内存黑板
# app.dependency_overrides: {} -> {get_db: override_get_db} -> {} -> 依赖替换映射 dict
# 内存库表变化: [] -> ['users']（用例运行） -> [] -> 阅后即焚的测试临时表
