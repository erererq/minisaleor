from sqlalchemy.orm import Session,selectinload

from app.products.schemas import ProductCreate,VariantCreate

from app.products.models import Product,ProductVariant,

from sqlalchemy import select,func

class ProductSlugExistsError(Exception):
    """商品 slug 已被占用时抛出的业务异常。"""

class VariantSkuExistsError(Exception):
    """SKU 编码重复时抛出的业务异常。"""

class ProductNotFoundError(Exception):
    """主商品不存在（或未上架不可见）时抛出的业务异常。"""

class VariantNotFoundError(Exception):
    """指定的 SKU 变体不存在时抛出的业务异常。"""

def create_product(db:Session,payload:ProductCreate)->Product:
    """创建主商品并可同时批量创建初始 SKU 变体。"""
    normalized_slug = payload.slug.strip().lower()
    if db.scalar(select(Product).where(Product.slug==normalized_slug)) is not None:
        return ProductSlugExistsError("该商品 slug 已存在")

    normalized_skus = [item.sku.strip().lower() for item in payload.variants]

    if len(normalized_skus)!=len(set(normalized_skus)):
        raise VariantSkuExistsError("请求中包含重复的 SKU")

    if normalized_skus:
        existing_sku = db.scalar(
            select(ProductVariant.sku).where(ProductVariant.sku.in_(normalized_skus))
        )
        if existing_sku is not None:
            raise VariantSkuExistsError(f"SKU 已存在: {existing_sku}")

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

    db.add(product)
    db.commit()
    return None

def list_products(
    db:Session,
    *,
    keyword:str|None=None,
    only_published:bool=True,
    page:int=1,
    page_size:int=20,
)->tuple[list[Product],int]:
    """按条件搜索并分页查询商品列表，返回 `(当前页商品列表, 总条数)`。"""
    filters=[]

    if only_published:
        filters.append(Product.is_published.is_(True))

    if keyword and keyword.strip():
        filters.append(Product.name.ilike(f"%{keyword.strip()}%"))

    total = db.scalar(select(func.count()).select_from(Product).where(*filters)) or 0

    stmt = (
        select(Product)
        .options(selectinload(Product.variants))
        .where(*filters)
        .order_by(Product.id.desc())
        .offset((page-1)*page_size)
        .limit(page_size)
    )

    items = list(db.scalars(stmt).all())
    return items,total

def get_product_by_id(
    db:Session,
    product_id:int,
    *,
    include_unpublished:bool=False,
)->Product:
    """按主键查询单个商品（含 variants）；查不到或未上架不可见时抛 ProductNotFoundError。"""
    stmt = select(Product).options(selectinload(Product.variants)).where(Product.id==product_id)

    if not include_unpublished:
        stmt = stmt.where(Product.is_published.is_(True))

    product=db.scalar(stmt)
    if product is None:
        raise ProductNotFoundError("商品不存在")
    return product

def add_variant(db:Session,product_id:int,payload:VariantCreate)->ProductVariant:
    """为已有商品追加一个新的规格变体（SKU）。"""
    if db.get(Product,product_id) is None:
        raise ProductNotFoundError("商品不存在")

    normalized_sku=payload.sku.strip().upper()
    if db.scalar(select(ProductVariant).where(ProductVariant.sku==normalized_sku)) is not None:
        return VariantSkuExistsError(f"SKU 已存在: {normalized_sku}")

    variant = ProductVariant(
        product_id=product_id,
        sku=normalized_sku,
        name=payload.name.strip(),
        price=payload.price,
        stock=payload.stock,
    )

    db.add(variant)
    db.commit()

    db.refresh(variant)
    return variant

def update_variant_stock(db:Session,variant_id:int,stock:int)->ProductVariant:
    """直接调整指定 SKU 的当前库存数量。"""
    variant=db.get(ProductVariant,variant_id)
    if variant is None:
        raise VariantNotFoundError("规格变体不存在")

    variant.stock = stock
    db.commit()
    db.refresh(variant)
    return variant