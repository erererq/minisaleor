# 🟥 [HAND-WRITE] 本文件是 Stage 3A 购物车数据库表设计（1 张明细表），需按业务需求手写。
# 为什么不建主表 Cart？因为目前每人只有 1 个购物车且无整车字段，直接按 user_id 聚合即可。

# 引入 UTC 与 datetime；删了下面 created_at 默认时间无法生成。
from datetime import UTC, datetime

# 引入建表约束与字段类型（UniqueConstraint 防同用户重复加同一 SKU，CheckConstraint 兜底数量 > 0）。
from sqlalchemy import (
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    UniqueConstraint,
)

# 【框架语法糖】Mapped/mapped_column 管列类型，relationship 用来顺着外键直接点出 SKU 与单价。
from sqlalchemy.orm import Mapped, mapped_column, relationship

# 跨文件引入公共花名册 Base；不继承它就不会被建表或被 alembic/env.py 扫描到。
from app.core.database import Base

# 跨文件引入 ProductVariant；既供下方 relationship 使用，也确保外键指向的父表已被加载。
from app.products.models import ProductVariant


# 类比“超市购物小票明细表”：同一个人买 3 种不同商品就占 3 行；
# 每行只存“谁(user_id) + 哪个 SKU(variant_id) + 几件(quantity)”，绝不存价格快照！
# 谁调用它：cart/service.py（加购/查询/改数量/删除/清空）与 alembic/env.py。
# Before -> After：类定义完成后，Base.metadata.tables 多出键 'cart_items'。
class CartItem(Base):
    """购物车明细表：存放每个用户购物车里的 SKU 及数量。"""

    # 显式指定数据库表名为 "cart_items"；删了 SQLAlchemy 不知道建什么表。
    __tablename__ = "cart_items"
    # 【通用规则】数据库层两道硬约束：
    # 1. UniqueConstraint 保证同一用户的同一个 SKU 最多只占 1 行（重复加购应累加 quantity）；
    # 2. CheckConstraint 兜底阻止 0 或负数数量混进数据库。
    __table_args__ = (
        UniqueConstraint("variant_id", "user_id", name="uq_cart_user_variant"),
        CheckConstraint("quantity>0", name="ck_cart_item_quantity_positive"),
    )

    # 明细行主键 ID（删单条时传的 item_id 就是它）：print(item.id) -> 1。
    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    # 归属买家 ID：外键指向 users.id；ondelete="CASCADE" 表示账号注销时自动清理其购物车。
    user_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("users.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    # 加购的规格 ID：外键指向 product_variants.id；SKU 下架删除时同步清理对应购物车行。
    variant_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("product_variants.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    # 加购件数：print(item.quantity) -> 2（普通 int，绝不在这里存单价或总价）。
    quantity: Mapped[int] = mapped_column(Integer, nullable=False)
    # 【通用规则】必须套 lambda 动态取当前 UTC 时间，否则所有记录创建时间全冻结在启动那一秒。
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # 【框架语法糖】内存关联属性（库里没这一列）：拿着 item.variant 可以实时读出最新 price；
    # 商家后台一旦调价，GET /cart 就能立刻反映最新单价，无需同步改购物车表。
    variant: Mapped[ProductVariant] = relationship()


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# CartItem: CartItem(id=1, user_id=2, variant_id=1, quantity=2) -> 购物车单行明细记录
# item.variant: ProductVariant(id=1, sku='KB-RED', price=Decimal('299.50')) -> 实时关联 SKU 对象
# Base.metadata.tables: 包含 'users', 'products', 'product_variants', 'cart_items' -> 4 张表 dict
