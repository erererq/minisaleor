# 🟥 [HAND-WRITE] 本文件是购物车核心纯业务层（增删查改、防越权、防超上限、实时算价），
# 绝不引入 HTTPException，所有错误统一抛自定义业务异常交给 router.py 翻译。

# 引入高精度 Decimal，保证金额汇总初值写 Decimal("0.00") 不丢精度。
from decimal import Decimal

# 引入 SQLAlchemy delete（批量清空）、func（统计条数）与 select（查询构造器）。
from sqlalchemy import delete, func, select

# 引入 Session 与 selectinload（批量预加载 variant -> product，彻底防 N+1 查询爆炸）。
from sqlalchemy.orm import Session, selectinload

# 跨文件引入购物车 ORM 表模型、Schema 与商品 SKU 模型。
from app.cart.models import CartItem
from app.cart.schemas import CartItemAdd, CartItemRead, CartItemUpdate, CartRead
from app.products.models import ProductVariant

# 【可选规范】抽成模块级常量，以后想把单人购物车种类上限从 100 改成 200 只改这一行。
MAX_CART_ITEMS = 100


# 【通用规则】4 个纯业务异常类；由本文件抛出，由 cart/router.py 统一捕获并转成 400/404。
class CartLimitExceededError(Exception):
    """购物车内 SKU 种类数量超出上限时抛出的业务异常。"""


class CartItemNotExistError(Exception):
    """指定购物车记录不存在（或不属于当前用户）时抛出的业务异常。"""


class VariantNotFoundError(Exception):
    """SKU 不存在或所属主商品已下架时抛出的业务异常。"""


class StockNotEnoughError(Exception):
    """加购或修改后数量超过当前可用库存时抛出的业务异常。"""


# 【可选规范】内部拼接辅助函数（下划线开头表示仅本文件复用）：
# 把 ORM 明细行 + 实时 SKU 拼成对外返回的 CartItemRead。
# 谁调用它：本文件的 get_cart、cart_add、cart_item_update。
def _to_cart_item_read(item: CartItem, variant: ProductVariant) -> CartItemRead:
    return CartItemRead(
        id=item.id,
        variant_id=item.variant_id,
        sku=variant.sku,
        # 顺着外键关系实时读主商品名与实时单价，绝不读过期的历史快照。
        product_name=variant.product.name,
        variant_name=variant.name,
        unit_price=variant.price,
        quantity=item.quantity,
        # 用 Decimal * int 精确算出单行小计：如 Decimal('299.50') * 2 == Decimal('599.00')。
        subtotal=variant.price * item.quantity,
    )


# 【通用规则】防越权核心查询：同时限定 id 和 user_id，别人即使猜中你的 item_id 也查不到！
# 谁调用它：本文件的 cart_item_update 与 cart_item_delete；找不到抛 CartItemNotExistError。
def get_cart_item_by_id(db: Session, user_id: int, item_id: int) -> CartItem:
    stmt = select(CartItem).where(CartItem.id == item_id, CartItem.user_id == user_id)
    cart_item = db.scalar(stmt)

    # 不区分“根本不存在”和“属于别人”，统一提示不存在（防止泄露别人有哪些记录）。
    if cart_item is None:
        raise CartItemNotExistError("查找的购物车记录不在")
    return cart_item


# 谁调用它：cart/router.py:read_cart。
# print(get_cart(db, 2)) -> CartRead(items=[...], total_quantity=4, total_amount=Decimal('1217.50'))
def get_cart(db: Session, user_id: int) -> CartItemRead:
    # 【通用规则】链式 selectinload：一次性把 CartItem -> ProductVariant -> Product 全捞回来，
    # 避免后面循环 _to_cart_item_read 时每行多发 2 条 SQL（防 N+1 查询爆炸）。
    stmt = (
        select(CartItem)
        .where(CartItem.user_id == user_id)
        .options(selectinload(CartItem.variant).selectinload(ProductVariant.product))
    )
    cart_items = db.scalars(stmt).all()

    items = [
        _to_cart_item_read(item, item.variant)
        for item in cart_items
    ]

    # 实时汇总整车总件数和总金额（初始值分别传 0 与 Decimal("0.00")，空列表时直接安全返回 0）。
    return CartRead(
        items=items,
        total_quantity=sum((i.quantity for i in items), 0),
        total_amount=sum((i.subtotal for i in items), Decimal("0.00")),
    )


# 谁调用它：cart/router.py:add_cart_item。
def cart_add(db: Session, user_id: int, payload: CartItemAdd) -> CartItemRead:
    # 先查目标 SKU；找不到或主商品未上架（is_published=False）一律按不可购买抛 404 异常。
    variant = db.get(ProductVariant, payload.variant_id,options=[selectinload(ProductVariant.product)])  # noqa: E501
    if variant is None or not variant.product.is_published:
        raise VariantNotFoundError("商品规格不存在或未上架")

    # 查当前用户购物车里是否已经加过这一个 SKU（对应表的 UniqueConstraint）。
    stmt = select(CartItem).where(
        CartItem.variant_id == payload.variant_id, CartItem.user_id == user_id
    )
    existing_item = db.scalar(stmt)

    # 计算“车里已有数量 + 本次新增数量”，确保累加后也不能突破当前真实库存！
    current_quantity = existing_item.quantity if existing_item is not None else 0
    if current_quantity + payload.quantity > variant.stock:
        raise StockNotEnoughError("库存不足")

    # 分支 A：车里已有同 SKU，不新增行，原地把 quantity 加上去。
    if existing_item is not None:
        existing_item.quantity = current_quantity + payload.quantity
        item = existing_item
    # 分支 B：车里还没有该 SKU，先检查当前用户的购物车种类条数是否达到上限再插入新行。
    else:
        item_count = db.execute(
            select(func.count()).select_from(CartItem).where(CartItem.user_id == user_id)
        ).scalar()
        if item_count >= 100:
            raise CartLimitExceededError("购物车中商品数量不能超过100")
        item = CartItem(
            user_id=user_id,
            variant_id=payload.variant_id,
            quantity=payload.quantity,
        )
        db.add(item)

    # Before -> After：提交落盘后通过 refresh 拿回新建行自增 id（以及 created_at）。
    db.commit()
    db.refresh(item)
    return _to_cart_item_read(item, variant)


# 谁调用它：cart/router.py:update_item_count。
def cart_item_update(
    db: Session, user_id: int, item_id: int, payload: CartItemUpdate
) -> CartRead:
    # 先用防越权查询确认这条记录确实存在且属于当前用户。
    item = get_cart_item_by_id(db, user_id, item_id)
    # 查最新 SKU 并预加载主商品信息，准备校验上架状态、库存和拼返回值。
    variant = db.get(
        ProductVariant, item.variant_id, options=[selectinload(ProductVariant.product)]
    )

    if variant is None or not variant.product.is_published:
        raise VariantNotFoundError("商品规格不存在或未上架")

    # 校验目标数量不能超过当前库存，然后落盘。
    if payload.quantity > variant.stock:
        raise StockNotEnoughError("库存不足")
    item.quantity = payload.quantity
    db.commit()
    return _to_cart_item_read(item, variant)


# 谁调用它：cart/router.py:delete_cart_item。
def cart_item_delete(db: Session, user_id: int, item_id: int) -> None:
    # 先经 get_cart_item_by_id 过掉归属权检查，防别人跨用户误删。
    item = get_cart_item_by_id(db, user_id, item_id)
    # Before -> After（返回 None）：标记删除并提交事务，库里这一行彻底移除。
    db.delete(item)
    db.commit()


# 谁调用它：cart/router.py:clear_user_cart（以后 Stage 3B 下单成功后也会复用清空逻辑）。
def cart_clear(db: Session, user_id: int) -> None:
    # 用批量 DELETE 语句直接按 user_id 一次性清掉该用户的全部行，不用先查出来循环删。
    stmt = delete(CartItem).where(CartItem.user_id == user_id)
    db.execute(stmt)
    db.commit()


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# MAX_CART_ITEMS: 100 -> 单个用户购物车种类上限 int
# existing_item: CartItem(id=1, quantity=2) 或 None -> 库里是否已有同 SKU
# cart_items: [CartItem(id=1, ...), CartItem(id=2, ...)] -> 当前用户购物车行列表
# get_cart(...) 返回值: CartRead(items=[...], total_quantity=4, total_amount=Decimal('1217.50'))
