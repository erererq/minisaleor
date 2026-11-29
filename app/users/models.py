# 🟥 [HAND-WRITE] 本文件是核心数据库表设计，必须按自己项目的业务实体和字段需求亲手编写。

# 引入 UTC 与 datetime；删了下面 created_at 默认时间无法生成。
from datetime import UTC, datetime

# 引入 SQLAlchemy 表字段类型（布尔、带时区时间、定长字符串）；删了下面列定义会报 NameError。
from sqlalchemy import Boolean, DateTime, String

# 【框架语法糖】引入 SQLAlchemy 2.0 现代注解 Mapped 和 mapped_column，获得完整 IDE 类型提示。
from sqlalchemy.orm import Mapped, mapped_column

# 跨文件引入 app/core/database.py 的公共花名册 Base；不继承它就不会被建表或迁移扫描到。
from app.core.database import Base


# 【通用规则】数据库表模型只描述“表长什么样”，不混入接口校验规则，防止把密码列暴露给前端。
# 谁调用它：users/service.py（增删查）、users/deps.py（鉴权）、users/router.py（返回类型）、
# alembic/env.py（自动生成迁移脚本时必须扫描它）。
# Before -> After：执行完此类定义后，Base.metadata.tables 多出键 'users'（对应7列建表结构）。
class User(Base):
    """用户数据库表模型（ORM Model）。"""

    # 【仅此特例】别把表名起成 "user"：user 是 PostgreSQL 保留关键字，换库会直接报 SQL 语法错。
    __tablename__ = "users"

    # 主键 ID：print(user.id) -> 1（落库前为 None，db.refresh 后拿到数据库自增整数）。
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # 【通用规则】库层兜底 unique=True + index=True，既加速按邮箱登录，又防并发写入重复邮箱。
    # print(user.email) -> 'alice@example.com'（普通 str）
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True, nullable=False)
    # 用户昵称：注册不传默认 ''；限制长度 100 防止超长文本撑爆字段。print(user.full_name) -> 'Alice'
    full_name: Mapped[str] = mapped_column(String(100), default="", nullable=False)
    # 存 Argon2 哈希串：print(user.hashed_password) -> '$argon2id$v=19$...'（绝不对外返回）。
    hashed_password: Mapped[str] = mapped_column(String(255), nullable=False)
    # 【通用规则】用软禁用标记代替物理 DELETE，避免删掉用户后导致历史订单全部找不到关联买家。
    # print(user.is_active) -> True（普通 bool）
    is_active: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 管理员权限标记：默认 False 防止普通注册越权；后续 Stage 2 商品上架接口会检查它。
    # print(user.is_admin) -> False（普通 bool）
    is_admin: Mapped[bool] = mapped_column(Boolean, default=False, nullable=False)

    # 类比“固定印章 vs 现看表盖章”：如果写成 default=datetime.now(UTC)（不包 lambda），
    # 就像刻一枚写死时间的手表印章——启动那秒算完一次，之后所有新用户的创建时间全一模一样！
    # 【通用规则】默认值若需动态计算（时间/UUID），必须传函数本身或套一层 lambda。
    # print(user.created_at) -> datetime(2026, 11, 29, 8, 0, 0, tzinfo=UTC)
    created_at: Mapped[datetime] = mapped_column(
        # 保留时区信息（换 PostgreSQL 时会对应生成 TIMESTAMPTZ 类型）。
        DateTime(timezone=True),
        # 每次插入新用户那一行时才调用该匿名函数，拿到当下真实 UTC 时间。
        default=lambda: datetime.now(UTC),
        # 创建时间不允许为空。
        nullable=False,
    )


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# User.__tablename__: 'users' -> 数据库里的表名 str
# user（实例化落库前）: User(id=None, email='alice@example.com', ...) -> 待入库行记录字典
# user（refresh 落库后）: User(id=1, email='alice@example.com', ...) -> 数据库真实行记录
# Base.metadata.tables['users']: Table('users', id, email, ...) -> 注册进花名册的表结构定义
