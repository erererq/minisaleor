# 🟩 [TEMPLATE] 本文件整个都是 SQLAlchemy 通用固定底座模板，看懂原理后新项目直接复制微调即可。

# 【可选规范】引入 Generator 类型注解标注 get_db()；删了不报错，但 IDE 无法提示 yield 出的类型。
from collections.abc import Generator

# 引入 create_engine 工厂函数创建底层连接池；删了下面 engine 无法创建，全站连不上数据库。
from sqlalchemy import create_engine

# 引入 DeclarativeBase（建表基类）、Session（会话类型）、sessionmaker（会话工厂）；删了全报错。
from sqlalchemy.orm import DeclarativeBase, Session, sessionmaker

# 跨文件引入 app/core/config.py 的配置单例 settings；删了拿不到 settings.database_url。
from app.core.config import settings


# 【通用规则】所有 ORM 表模型的公共花名册（内部维护 Base.metadata 记录全部表结构）。
# 谁调用它：users/models.py 继承它；alembic/env.py 和 tests/conftest.py 靠它建表/对比表。
# print(list(Base.metadata.tables.keys())) -> 导入 models.py 前为 []，导入后变为 ['users']。
class Base(DeclarativeBase):
    """所有 SQLAlchemy ORM 数据模型的统一基类。"""


# 【仅此特例】SQLite 像个有洁癖的单人厨师，默认只允许“创建连接的那个线程”操作自己；
# FastAPI 普通 def 路由跑在线程池，不加这行并发时必炸 ProgrammingError（跨线程报错）。
# 但换成 PostgreSQL 绝对不能传这个参数（传了启动直接报错），所以必须用 if 判断做隔离。
# print(connect_args) -> SQLite 时为 {'check_same_thread': False}，PostgreSQL 时为 {}。
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}

# 【通用规则】全局唯一的数据库引擎（存好地址和连接池的“总拨号器”）；删了无法跟数据库对话。
# print(engine) -> Engine(sqlite:///./mini_saleor.db)（类似带连接池的 open() 拨号器）。
engine = create_engine(
    # 传入配置里的数据库地址，决定连本地 SQLite 文件还是远程 PostgreSQL。
    settings.database_url,
    # 把上面的 SQLite 跨线程放行参数传给驱动；PostgreSQL 时为空字典 {} 不生效。
    connect_args=connect_args,
    # 【可选规范】普通 bool 开关：排查 SQL 慢查询可改 True 打印每条 SQL，平时保持 False。
    echo=False,
)

# 【通用规则】会话工厂（每次调用 SessionLocal() 都会造一个全新 Session，本身不是连接）。
# 类比：每次调用就像执行一次局部 `open_session()`；删了下方 get_db 无法工作。
SessionLocal = sessionmaker(
    # 绑定上面建好的全局引擎，告诉每个新造出来的 Session 该去连哪个库。
    bind=engine,
    # 【通用规则】bool 开关：关闭自动提交，防止“建订单+扣库存”执行一半报错却已部分落库。
    autocommit=False,
    # 【可选规范】bool 开关：由代码显式控制刷新时机，避免查询前意外触发未准备好的 flush。
    autoflush=False,
)


# 类比“酒店房卡”：每个客人（HTTP 请求）进来领一张独立房卡，退房时必须收回，否则房间被占满。
# 【通用规则】每个请求独享一个 db，若共用全局 db 会导致并发请求互相污染事务甚至直接卡死。
# 谁调用它：users/deps.py 和 users/router.py 通过 Depends(get_db) 注入；tests/conftest.py 替换它。
def get_db() -> Generator[Session, None, None]:
    """FastAPI 依赖注入：为每个 HTTP 请求分配独立数据库会话，并在请求结束时关闭。"""
    # 为当前这一次 HTTP 请求造一张全新会话“房卡”：print(db) -> <Session active=True>。
    db = SessionLocal()
    # 用 try...finally 包住，确保就算接口函数里抛了异常，最后也一定能走到关闭逻辑。
    try:
        # 【框架语法糖】yield 暂停并把 <Session> 交给接口；接口跑完（哪怕报错）必走 finally。
        yield db
    # 无论接口正常返回还是报错退出，FastAPI 都会在请求收尾阶段自动执行到这里。
    finally:
        # Before -> After：调用前 db 占着一条连接；调用 db.close()（返回 None）后连接归还连接池。
        # 删了这行，请求一多数据库连接池很快耗尽，后续所有请求都会超时卡死。
        db.close()


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# Base.metadata.tables: {} -> {'users': Table(...)} -> 登记表结构的全局 dict
# connect_args: {'check_same_thread': False} 或 {} -> 驱动参数 dict
# engine: Engine(sqlite:///./mini_saleor.db) -> 存好地址和连接池的拨号器
# SessionLocal: sessionmaker(...) -> 生产单次数据库会话的工厂函数
# db: <Session active=True> -> 单次请求借用的“数据库房卡”对象
