# 🟥 [HAND-WRITE] 本文件是 Stage 2 核心电商数据建模（对标 Saleor 的 product + warehouse），
# 必须按业务需求手写，理解“为什么要拆成主商品 SPU 和规格变体 SKU 两张表”。

# 引入 UTC 与 datetime；删了下面 created_at 默认时间无法生成。
from datetime import UTC, datetime

# 【通用规则】金额必须用高精度 Decimal（不要用 float！），
# 否则会出现 `0.1 + 0.2 == 0.30000000000000004` 这种算错几分钱的经典金融事故。
from decimal import Decimal

# 引入建表约束与字段类型（CheckConstraint 兜底价格/库存不为负，ForeignKey 关联主表）；删了报错。
from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    Numeric,
    String,
    Text,
)

# 【框架语法糖】Mapped/mapped_column 管列类型，relationship 管主子表双向关联列表。
from sqlalchemy.orm import Mapped, mapped_column, relationship

# 跨文件引入公共花名册 Base；不继承它就不会被建表或被 alembic/env.py 扫描到。
from app.core.database import Base


# 类比“一款手机（SPU）vs 它的多个配置版本（SKU）”：
# Product 是公共门面（如“iPhone 16”，存名字、介绍、是否上架）；价格和库存不挂这里！
# 谁调用它：products/service.py（增删查）、products/router.py、alembic/env.py。
# Before -> After：类定义完成后，Base.metadata.tables 多出键 'products'。
class Product(Base):
    """主商品表（SPU）：存放一款商品跨规格共享的公共信息。"""

    # 显式指定表名为 "products"；删了 SQLAlchemy 不知道建什么表。
    __tablename__ = "products"

    # 主键 ID：print(product.id) -> 1（落库前为 None，db.refresh 后拿到自增整数）。
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # 商品名称，加 index=True 加速后续按名称搜索：print(product.name) -> '机械键盘 K8'。
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=False)
    # 【通用规则】对标 Saleor 的 slug：URL 友好唯一标识（如 'mech-keyboard-k8'），防重复建品。
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True, nullable=False)
    # 长文本详情描述（Text 不限 255 长度）；注册时不传默认 ''。
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    # 【通用规则】上架开关（bool）：下架后数据库保留记录（防历史订单断链），只是列表不可见。
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    # 【通用规则】必须套 lambda 动态取当前时间，否则全站商品创建时间全停在启动那一秒。
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # 【框架语法糖】一对多关系属性（数据库里没有这一列！只是 Python 内存里的列表）：
    # print(product.variants) -> [ProductVariant(sku='KB-RED', ...), ...]（普通 list）。
    # cascade="all, delete-orphan"：删掉主商品时自动连带清理下面所有孤儿变体，不留垃圾。
    variants: Mapped[list["ProductVariant"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan",
    )


# 类比“同一款键盘下的不同颜色/轴体版本（SKU）”：
# 真正被放进购物车、被扣库存、标具体售价的，永远是具体的某一个 ProductVariant！
# Before -> After：类定义完成后，Base.metadata.tables 多出键 'product_variants'。
class ProductVariant(Base):
    """商品规格变体表（SKU）：存放具体可售卖规格的价格与库存。"""

    __tablename__ = "product_variants"
    # 【通用规则】数据库层兜底约束（CheckConstraint）：即使代码有 bug，数据库也绝不接受负数！
    # 后面 Stage 3 并发扣库存时，这条 stock >= 0 约束就是防止超卖的最后一道铁闸。
    __table_args__ = (
        CheckConstraint("price >= 0", name="ck_variant_price_non_negative"),
        CheckConstraint("stock >= 0", name="ck_variant_stock_non_negative"),
    )

    # 变体主键 ID：print(variant.id) -> 1。
    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    # 【通用规则】外键指向 products.id；ondelete="CASCADE" 保证主商品删除时库里同步级联删除。
    product_id: Mapped[int] = mapped_column(
        ForeignKey("products.id", ondelete="CASCADE"),
        index=True,
        nullable=False,
    )
    # 【通用规则】全站唯一的库存编码（如 'KB-K8-RED'）；加 unique+index 加速扫码/下单查询。
    sku: Mapped[str] = mapped_column(String(64), unique=True, index=True, nullable=False)
    # 规格名称：print(variant.name) -> '红轴版'（普通 str）。
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    # 【通用规则】Numeric(10, 2) 对应定点小数，最多 10 位数字含 2 位小数（最大 99999999.99）。
    # print(variant.price) -> Decimal('299.00')（精确小数，绝不用 float）。
    price: Mapped[Decimal] = mapped_column(Numeric(10, 2), nullable=False)
    # 当前可售库存件数：print(variant.stock) -> 50（普通 int，Stage 3 下单时会扣减它）。
    stock: Mapped[int] = mapped_column(Integer, default=0, nullable=False)
    # 创建时间同样套 lambda 动态生成。
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        default=lambda: datetime.now(UTC),
        nullable=False,
    )

    # 【框架语法糖】反向关联属性：拿着 variant.product 可以直接点出所属的 Product 对象。
    product: Mapped[Product] = relationship(back_populates="variants")


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# Product: Product(id=1, name='机械键盘 K8', slug='mech-k8', variants=[...]) -> SPU 主表行
# ProductVariant: ProductVariant(id=1, sku='KB-RED', price=Decimal('299.00')) -> SKU 子表行
# Base.metadata.tables: 包含 'users', 'products', 'product_variants' -> 3 张表结构 dict
