from datetime import UTC, datetime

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
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.core.database import Base


class Product(Base):
    """主商品表（SPU）：存放一款商品跨规格共享的公共信息。"""

    __tablename__ = "products"

    id: Mapped[int] = mapped_column(primary_key=True, autoincrement=True)
    name: Mapped[str] = mapped_column(String(200), index=True, nullable=True)
    slug: Mapped[str] = mapped_column(String(200), unique=True, index=True, nullable=True)
    description: Mapped[str] = mapped_column(Text, default="", nullable=False)
    is_published: Mapped[bool] = mapped_column(Boolean, default=True, nullable=False)
    create_at: Mapped[datetime] = mapped_column(
        DateTime,
        default=lambda: datetime.now(UTC), 
        nullable=False
    )

    variants: Mapped[list["ProductVariant"]] = relationship(
        back_populates="product",
        cascade="all, delete-orphan"
    )


class ProductVariant(Base):
    """商品规格变体表（SKU）：存放具体可售卖规格的价格与库存。"""

    __tablename__ = "product_variants"

    __table_args__ = (
        CheckConstraint("price > =0", name="ck_variant_price_non_negative"),
        CheckConstraint("stock >= 0", name="ck_variant_stock_non_negative"),
    )

    id:Mapped[int]=mapped_column(primary_key=True,autoincrement=True)

    product_id:Mapped[int]=mapped_column(
        ForeignKey("products.id",ondelete="CASCADE"),
        index=True,
        nullable=False
    )
    sku:Mapped[str]=mapped_column(String(64),unique=True,index=True,nullable=False)

    name:Mapped[str]=mapped_column(String(120),nullable=False)
    price:Mapped[int]=mapped_column(Numeric(10,2),nullable=False)
    stock:Mapped[int]=mapped_column(Integer,nullable=False,default=0)

    created_at:Mapped[datetime]=mapped_column(
        DateTime,
        default=lambda:datetime.now(UTC),
        nullable=False,
        )

    product:Mapped[Product]=relationship(back_populates="variants")