# 🟦 [AUTO-GEN] 本文件由 `alembic init alembic` 自动生成，80% 不用自己写/背诵！
# 🟨 [MANUAL-EDIT] 整份文件只需手动改 4 处：导模型、set_main_option、target_metadata、batch 模式。

# 🟦 [AUTO-GEN] 引入标准库日志配置加载器，读取 alembic.ini 里的日志级别；删了缺少详细日志。
from logging.config import fileConfig

# 🟦 [AUTO-GEN] 引入引擎构造器与 NullPool（迁移脚本跑完即退）；删了无法连库改表。
from sqlalchemy import engine_from_config, pool

# 🟦 [AUTO-GEN] 引入 Alembic 运行时上下文对象，用于读取配置和执行迁移；删了整套迁移失效。
from alembic import context

# 🟨 [MANUAL-EDIT] 手动补入 1/4：导入购物车模型，确保 Base.metadata 能扫描到 cart_items 表。
from app.cart import models as cart_models  # noqa: F401

# 🟨 [MANUAL-EDIT] 手动补入 1/4：跨文件引入 settings，避免在 alembic.ini 里硬编码密码。
from app.core.config import settings

# 🟨 [MANUAL-EDIT] 手动补入 1/4：跨文件引入 Base，Alembic 靠 Base.metadata 知道有哪些表。
from app.core.database import Base

# 🟨 [MANUAL-EDIT] 手动补入 1/4（# noqa: F401 用来压制未使用警告，绝对不能删！）：
# Before -> After：导入前 list(Base.metadata.tables.keys()) 为 []；
# 导入 cart、products 和 users 模型后变为 ['cart_items', 'products', 'product_variants', 'users']。
from app.products import models as products_models  # noqa: F401
from app.users import models as users_models  # noqa: F401

# 🟦 [AUTO-GEN] 拿到解析后的 alembic.ini 配置容器（等价于两层套娃 dict + 文件路径字符串）：
# print(config.config_file_name) -> 'E:\\project\\...\\mini-saleor\\alembic.ini'
# print(config.get_section('alembic')) ->
# {'script_location': 'alembic', 'prepend_sys_path': '.', ...}
config = context.config
# print("看看config",vars(config))

# 🟨 [MANUAL-EDIT] 手动补入 2/4：用 settings.database_url 动态覆盖 alembic.ini，防密码硬编码。
# Before -> After（返回 None）：执行前 'alembic' 字典只有 3 个键（无 'sqlalchemy.url'）；
# 执行后等价于 config['alembic']['sqlalchemy.url'] = 'sqlite:///./mini_saleor.db'（变 4 个键）。
config.set_main_option("sqlalchemy.url", settings.database_url)

# 🟦 [AUTO-GEN] 若存在 alembic.ini 文件路径（此时为 True），按 [logger_*] 初始化日志开关。
if config.config_file_name is not None:
    # Before -> After（返回 None）：把全局 logging 级别从默认 WARN 改成 alembic=INFO 等，
    # 执行后终端才会打印 `INFO [alembic.runtime.migration] Running upgrade ...`。
    fileConfig(config.config_file_name)

# 🟨 [MANUAL-EDIT] 手动改写 3/4：原模板这里是 None，必须改成 Base.metadata 才能自动检测模型！
# print(list(target_metadata.tables.keys())) ->
# ['cart_items', 'products', 'product_variants', 'users']。
target_metadata = Base.metadata


# 🟦 [AUTO-GEN] 离线模式给 DBA 看纯 SQL 审计用（alembic upgrade head --sql）；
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
        # 🟨 [MANUAL-EDIT] 手动补入 4/4（离线）：兼容 SQLite 的批处理改表模式。
        render_as_batch=True,
    )

    # 开启迁移事务并依次把版本脚本里的 SQL 文本直接打印到屏幕。
    with context.begin_transaction():
        context.run_migrations()


# 🟦 [AUTO-GEN] 在线模式：平时运行 `alembic upgrade head` 真正改库时走这里；删了无法落库。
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
            # 🟨 [MANUAL-EDIT] 手动补入 4/4（在线）：SQLite 不支持直接删列/改约束；
            # 开启 render_as_batch=True 后 Alembic 会“建新表 -> 导数据 -> 换表名”绕过限制，
            # 换成 PostgreSQL 后留着也无害，主要就是为了救 SQLite。
            render_as_batch=True,
        )

        # 【通用规则】把迁移步骤包在事务里，中途某一步 SQL 失败就自动回滚，防止库结构改到一半残废。
        with context.begin_transaction():
            # Before -> After（返回 None）：首次升级前库内表为 []；
            # 执行后按 alembic/versions/ 跑完脚本，库内表变为 ['alembic_version', 'users']。
            context.run_migrations()


# 🟦 [AUTO-GEN] 不带 --sql 时 is_offline_mode() -> False（进在线模式）；带 --sql 时为 True。
if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# config: {'alembic': {'script_location': 'alembic', 'sqlalchemy.url': ...}} -> 两层 dict
# target_metadata: {'users': ..., 'products': ..., 'product_variants': ..., 'cart_items': ...}
# context.is_offline_mode(): False（加 --sql 时为 True） -> 普通 bool 开关
# connectable: Engine(sqlite:///./mini_saleor.db) -> 存好地址的数据库拨号器
# connection: <Connection closed=False> -> open() 拿到的已打开文件句柄
# render_as_batch: True -> 普通 bool 开关（SQLite 改表兼容模式）
