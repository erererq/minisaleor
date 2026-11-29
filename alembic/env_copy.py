from logging.config import fileConfig

from sqlalchemy import engine_from_config,pool

from alembic import context

from app.core.config import settings

from app.core.database import Base

from app.users import models as users_models

config = context.config

config.set_main_option("sqlalchemy.url", settings.database_url)

# 若存在 alembic.ini 文件路径（此时为 True），就按里面的 [logger_*] 初始化终端日志开关。
if config.config_file_name is not None:
    # Before -> After（返回 None）：把全局 logging 级别从默认 WARN 改成 alembic=INFO 等，
    # 执行后终端才会打印 `INFO [alembic.runtime.migration] Running upgrade ...`。
    fileConfig(config.config_file_name)

# 给表结构字典起别名：print(list(target_metadata.tables.keys())) -> ['users']。
target_metadata = Base.metadata


# 【可选规范】离线模式给 DBA 看纯 SQL 审计用（alembic upgrade head --sql）；
# 平时本地开发走下方在线模式。
def run_migrations_offline() -> None:
    """离线模式：仅输出 SQL 语句，不直接连接数据库。"""
    # 读取前面动态塞进去的地址：print(url) -> 'sqlite:///./mini_saleor.db'（str）。
    url = config.get_main_option("sqlalchemy.url")
    # Before -> After（返回 None）：把离线“施工工单”写入 context 内部字典，不真正连库：
    # {'url': 'sqlite:///./mini_saleor.db', 'target_metadata': {'users': ...},
    #  'literal_binds': True, 'render_as_batch': True}
    context.configure(
        # 传入数据库 URL 识别 SQL 方言。
        url=url,
        # 传入全部 ORM 表结构定义。
        target_metadata=target_metadata,
        # 把 SQL 参数直接写死进语句里，方便导出一份可直接执行的纯 .sql 文件。
        literal_binds=True,
        # 指定参数占位符风格为命名参数字典。
        dialect_opts={"paramstyle": "named"},
        # 【仅此特例】原因同下：兼容 SQLite 的批处理改表模式。
        render_as_batch=True,
    )

    # 开启迁移事务并依次把版本脚本里的 SQL 文本直接打印到屏幕。
    with context.begin_transaction():
        context.run_migrations()


# 在线迁移模式：平时运行 `alembic upgrade head` 真正执行建表改表时走这里；删了无法落库。
def run_migrations_online() -> None:
    """在线模式：连接数据库并执行迁移。"""
    # 迁移脚本跑完即退出，用 NullPool 省得开一个长连接池占资源。
    # print(connectable) -> Engine(sqlite:///./mini_saleor.db)（存好地址的数据库拨号器）。
    connectable = engine_from_config(
        # 读取 alembic.ini 中 [alembic] 节的 4 键字典（包含刚注入的 'sqlalchemy.url'）。
        config.get_section(config.config_ini_section, {}),
        # 像字典过滤器：只挑 'sqlalchemy.' 开头的键并去掉前缀，内部变成 {'url': 'sqlite:///...'}。
        prefix="sqlalchemy.",
        # 等价于开关 reuse_connection=False：迁移完立即彻底断开连接。
        poolclass=pool.NullPool,
    )

    # 真正打开数据库文件（类比 with open('mini_saleor.db') as f）：
    # print(connection.closed) -> with 块内为 False，退出块后自动变为 True。
    with connectable.connect() as connection:
        # Before -> After（返回 None）：把“施工工单”填进 context 内部状态字典：
        # {'connection': <已打开连接>, 'target_metadata': {'users': ...}, 'render_as_batch': True}
        context.configure(
            # 传入已建立的数据库连接对象（文件句柄）。
            connection=connection,
            # 传入全部 ORM 表结构元数据。
            target_metadata=target_metadata,
            # 【仅此特例】SQLite 历史限制极多（直接删列/改约束必报 OperationalError）；
            # 开启 render_as_batch=True 会让 Alembic 自动“建新表 -> 导数据 -> 换表名”绕过限制，
            # 换成 PostgreSQL 后即使留着也无害，但主要就是为了救 SQLite。
            render_as_batch=True,
        )

        # 【通用规则】把迁移步骤包在事务里，中途某一步 SQL 失败就自动回滚，防止库结构改到一半残废。
        with context.begin_transaction():
            # Before -> After（返回 None）：首次升级前库内表为 []；
            # 执行后按 alembic/versions/ 跑完脚本，库内表变为 ['alembic_version', 'users']。
            context.run_migrations()


# 命令行不带 --sql 时 print(context.is_offline_mode()) -> False（进在线模式）；
# 命令行加了 --sql 时返回 True（进离线模式只打印 SQL）。
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
