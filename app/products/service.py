# 🟥 [HAND-WRITE] 本文件是商品与库存的核心纯业务层，不耦合 HTTPException，方便复用与单测。

# 引入 SQLAlchemy 聚合计数 func 与查询构造器 select；删了无法分页统计和查询。
from sqlalchemy import func, select

# 引入 Session 类型与 selectinload（批量预加载关联子表，防止 N+1 查询性能灾难）。
from sqlalchemy.orm import Session, selectinload

# 跨文件引入主商品与 SKU 变体 ORM 模型。
from app.products.models import Product, ProductVariant

# 跨文件引入创建商品和变体的入参契约模型。
from app.products.schemas import ProductCreate, VariantCreate


# 【通用规则】4 个纯业务异常类，由本文件抛出、由 products/router.py 统一接住翻译成 400/404。
class ProductSlugExistsError(Exception):
    """商品 slug 已被占用时抛出的业务异常。"""


class VariantSkuExistsError(Exception):
    """SKU 编码重复时抛出的业务异常。"""


class ProductNotFoundError(Exception):
    """主商品不存在（或未上架不可见）时抛出的业务异常。"""


class VariantNotFoundError(Exception):
    """指定的 SKU 变体不存在时抛出的业务异常。"""


# 谁调用它：products/router.py:create_product_endpoint。
def create_product(db: Session, payload: ProductCreate) -> Product:
    """创建主商品并可同时批量创建初始 SKU 变体。"""
    # 【可选规范】slug 统一去空格转小写：'Mech-K8' -> 'mech-k8'。
    normalized_slug = payload.slug.strip().lower()
    # 先查库里是否已有同 slug 商品，有则立刻抛业务异常（防止撞 unique 约束炸 500）。
    if db.scalar(select(Product).where(Product.slug == normalized_slug)) is not None:
        raise ProductSlugExistsError("该商品 slug 已存在")

    # 【可选规范】把同一请求里所有 SKU 统一转大写并去空格，
    # 例如 ['kb-red', 'kb-blue'] -> ['KB-RED', 'KB-BLUE']。
    normalized_skus = [item.sku.strip().upper() for item in payload.variants]
    # 拦截“同一次请求里自己传了两个一模一样 SKU”的低级错误（len < set 则说明有重复）。
    if len(normalized_skus) != len(set(normalized_skus)):
        raise VariantSkuExistsError("请求中包含重复的 SKU")

    # 只要请求带了初始 SKU，就一次性用 IN 查询查重（1 条 SQL 查全部，不用在循环里反复查库）。
    if normalized_skus:
        existing_sku = db.scalar(
            select(ProductVariant.sku).where(ProductVariant.sku.in_(normalized_skus))
        )
        if existing_sku is not None:
            raise VariantSkuExistsError(f"SKU 已存在: {existing_sku}")

    # 在内存里组装好主商品，并直接把变体列表挂到 product.variants 上（SQLAlchemy 会一并入库）。
    product = Product(
        name=payload.name.strip(),
        slug=normalized_slug,
        description=payload.description.strip(),
        is_published=payload.is_published,
        variants=[
            ProductVariant(
                sku=item.sku.strip().upper(),
                name=item.name.strip(),
                price=item.price,
                stock=item.stock,
            )
            for item in payload.variants
        ],
    )
    # Before -> After（返回 None）：加入待提交队列 -> 事务落盘写入 products 和 product_variants。
    db.add(product)
    db.commit()
    # 重新按 id + selectinload 捞一遍完整对象，确保 product.id 和 product.variants 全部就绪。
    return get_product_by_id(db, product.id, include_unpublished=True)


# 谁调用它：products/router.py:list_products_endpoint。
# print(list_products(db, keyword="键盘", page=1, page_size=20)) -> ([Product(...)], 1)
def list_products(
    db: Session,
    *,
    keyword: str | None = None,
    only_published: bool = True,
    page: int = 1,
    page_size: int = 20,
) -> tuple[list[Product], int]:
    """按条件搜索并分页查询商品列表，返回 `(当前页商品列表, 总条数)`。"""
    # 动态拼装 SQL WHERE 条件列表，条件为空时查全表。
    filters = []
    # 前台列表默认只展示已上架商品（is_published=True），下架商品自动隐藏。
    if only_published:
        filters.append(Product.is_published.is_(True))
    # 若传了搜索词（去空格后非空），用 ilike 做不区分大小写的模糊匹配（LIKE '%词%'）。
    if keyword and keyword.strip():
        filters.append(Product.name.ilike(f"%{keyword.strip()}%"))

    # 先让数据库算总数 total（如 25），绝不把全表拉进 Python 再 len()！
    total = db.scalar(select(func.count()).select_from(Product).where(*filters)) or 0

    # 类比“一次去仓库把 20 个商品的 SKU 全搬回来，而不是跑 20 趟”：
    # 【通用规则】selectinload(Product.variants) 会发第 2 条 `WHERE product_id IN (...)`
    # 批量捞取全部 SKU，彻底避免“1+20 次 N+1 查询爆炸”（对标 Saleor 的 DataLoader）。
    stmt = (
        select(Product)
        .options(selectinload(Product.variants))
        .where(*filters)
        .order_by(Product.id.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    # 把当前页结果转成普通 list 返回，外层可直接与 total 组装分页响应。
    items = list(db.scalars(stmt).all())
    return items, total


# 谁调用它：本文件 create_product、products/router.py:get_product_detail。
def get_product_by_id(
    db: Session,
    product_id: int,
    *,
    include_unpublished: bool = False,
) -> Product:
    """按主键查询单个商品（含 variants）；查不到或未上架不可见时抛 ProductNotFoundError。"""
    # 构造带 selectinload 预加载的查询，确保返回的 product.variants 已经填好。
    stmt = select(Product).options(selectinload(Product.variants)).where(Product.id == product_id)
    # 前台详情页默认不允许查看未上架商品，和“不存在”一样抛 NotFound（不暴露下架品存在）。
    if not include_unpublished:
        stmt = stmt.where(Product.is_published.is_(True))

    product = db.scalar(stmt)
    if product is None:
        raise ProductNotFoundError("商品不存在")
    return product


# 谁调用它：products/router.py:add_variant_endpoint。
def add_variant(db: Session, product_id: int, payload: VariantCreate) -> ProductVariant:
    """为已有商品追加一个新的规格变体（SKU）。"""
    # 先确认主商品真的存在，防止给不存在的 product_id 挂 SKU 触发外键报错 500。
    if db.get(Product, product_id) is None:
        raise ProductNotFoundError("商品不存在")

    # 统一转大写后查重，防止 'kb-red' 和 'KB-RED' 并存。
    normalized_sku = payload.sku.strip().upper()
    if db.scalar(select(ProductVariant).where(ProductVariant.sku == normalized_sku)) is not None:
        raise VariantSkuExistsError(f"SKU 已存在: {normalized_sku}")

    # 构造新变体记录并持久化。
    variant = ProductVariant(
        product_id=product_id,
        sku=normalized_sku,
        name=payload.name.strip(),
        price=payload.price,
        stock=payload.stock,
    )
    db.add(variant)
    db.commit()
    # Before -> After：refresh 后 variant.id 从 None 变成数据库分配的自增整数。
    db.refresh(variant)
    return variant


# 谁调用它：products/router.py:update_variant_stock_endpoint。
def update_variant_stock(db: Session, variant_id: int, stock: int) -> ProductVariant:
    """直接调整指定 SKU 的当前库存数量。"""
    # 先按主键查出 SKU 记录，找不到就抛业务异常转 404。
    variant = db.get(ProductVariant, variant_id)
    if variant is None:
        raise VariantNotFoundError("规格变体不存在")

    # Before -> After：修改内存字段 -> commit 落盘 -> refresh 刷新最新状态返回。
    variant.stock = stock
    db.commit()
    db.refresh(variant)
    return variant


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# normalized_slug: 'mech-k8' -> 统一小写的 URL 标识 str
# normalized_skus: ['KB-RED', 'KB-BLUE'] -> 统一大写的 SKU 列表 list[str]
# filters: [Product.is_published.is_(True), ...] -> SQL WHERE 条件列表 list
# selectinload(Product.variants): 发 `WHERE product_id IN (1, 2, ...)` -> 批量预加载（防 N+1）
# list_products(...) 返回值: ([Product(id=1, ...)], 1) -> (当前页列表, 总条数) tuple
