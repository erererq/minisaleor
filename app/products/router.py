# 🟥 [HAND-WRITE] 本文件定义商品与库存的 5 个接口（前台公开查 + 后台管理员写），
# 直观展示“读操作公开、写操作用 Depends(get_current_admin) 上锁”的电商常见权限边界。

# 【框架语法糖】引入 Annotated 配合 Depends(...) 声明依赖注入参数。
from typing import Annotated

# 引入路由容器、依赖、HTTP 异常、Query 查询参数校验与状态码常量；删了无法定义接口。
from fastapi import APIRouter, Depends, HTTPException, Query, status

# 【可选规范】引入 Session 类型注解，获得数据库会话补全提示。
from sqlalchemy.orm import Session

# 跨文件引入请求级数据库会话依赖。
from app.core.database import get_db

# 跨文件引入所有商品与变体的 Schema（入参校验 + 出参脱敏/分页包装）。
from app.products.schemas import (
    ProductCreate,
    ProductListResponse,
    ProductRead,
    VariantCreate,
    VariantRead,
    VariantStockUpdate,
)

# 跨文件引入纯业务异常与服务函数；路由层自己不写 SQL，只负责异常翻译。
from app.products.service import (
    ProductNotFoundError,
    ProductSlugExistsError,
    VariantNotFoundError,
    VariantSkuExistsError,
    add_variant,
    create_product,
    get_product_by_id,
    list_products,
    update_variant_stock,
)

# 跨文件引入管理员守门依赖；谁调这些写接口都必须带管理员 Token（否则 401/403）。
from app.users.deps import get_current_admin

# 跨文件引入 User 类型标注，用于标注 _admin 参数类型。
from app.users.models import User

# 【通用规则】商品域子路由器；谁挂载它：app/main.py 通过 app.include_router(products_router)。
products_router = APIRouter(prefix="/api/v1/products", tags=["products"])


# 接口 1（管理员写）：创建主商品 SPU（可顺带一起建多个 SKU 变体）。
@products_router.post(
    "",
    response_model=ProductRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建商品（仅管理员）",
)
def create_product_endpoint(
    payload: ProductCreate,
    db: Annotated[Session, Depends(get_db)],
    # 参数名带下划线表示“函数体里用不到它，但靠 Depends(get_current_admin) 提前拦住非管理员”。
    _admin: Annotated[User, Depends(get_current_admin)],
) -> ProductRead:
    """管理员创建新商品及初始 SKU 变体。"""
    # 接住 slug 或 sku 冲突的纯业务异常，翻译成前端能看懂的 HTTP 400。
    try:
        product = create_product(db, payload)
        return ProductRead.model_validate(product)
    except (ProductSlugExistsError, VariantSkuExistsError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# 接口 2（公开读）：搜索与分页获取已上架商品列表。
@products_router.get(
    "",
    response_model=ProductListResponse,
    summary="商品列表（搜索与分页）",
)
def list_products_endpoint(
    db: Annotated[Session, Depends(get_db)],
    # URL 查询参数：例如 GET /api/v1/products?keyword=键盘&page=1&page_size=20
    keyword: str | None = None,
    # 用 Query 限制 page >= 1、page_size 在 1~100 之间，防止一次传 100 万把内存查爆。
    page: int = Query(default=1, ge=1),
    page_size: int = Query(default=20, ge=1, le=100),
) -> ProductListResponse:
    """公开查询已上架商品，支持按名称关键词搜索与分页。"""
    items, total = list_products(
        db,
        keyword=keyword,
        only_published=True,
        page=page,
        page_size=page_size,
    )
    # 组装成标准分页结构：{'items': [...], 'total': 25, 'page': 1, 'page_size': 20}。
    return ProductListResponse(
        items=[ProductRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size,
    )


# 接口 3（公开读）：查看单个已上架商品详情（包含其下所有 SKU 变体）。
@products_router.get(
    "/{product_id}",
    response_model=ProductRead,
    summary="获取商品详情",
)
def get_product_detail(
    product_id: int,
    db: Annotated[Session, Depends(get_db)],
) -> ProductRead:
    """根据商品 ID 获取已上架商品及其规格变体。"""
    # 查不到或未上架统一翻译成 HTTP 404。
    try:
        product = get_product_by_id(db, product_id, include_unpublished=False)
        return ProductRead.model_validate(product)
    except ProductNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


# 接口 4（管理员写）：给已有主商品追加一个新规格 SKU。
@products_router.post(
    "/{product_id}/variants",
    response_model=VariantRead,
    status_code=status.HTTP_201_CREATED,
    summary="新增商品规格 SKU（仅管理员）",
)
def add_variant_endpoint(
    product_id: int,
    payload: VariantCreate,
    db: Annotated[Session, Depends(get_db)],
    _admin: Annotated[User, Depends(get_current_admin)],
) -> VariantRead:
    """管理员为已有商品添加新的 SKU 变体。"""
    try:
        variant = add_variant(db, product_id, payload)
        return VariantRead.model_validate(variant)
    except ProductNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc
    except VariantSkuExistsError as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# 接口 5（管理员写）：单独调整某个 SKU 的库存件数。
@products_router.patch(
    "/variants/{variant_id}/stock",
    response_model=VariantRead,
    summary="调整 SKU 库存（仅管理员）",
)
def update_variant_stock_endpoint(
    variant_id: int,
    payload: VariantStockUpdate,
    db: Annotated[Session, Depends(get_db)],
    _admin: Annotated[User, Depends(get_current_admin)],
) -> VariantRead:
    """管理员更新指定 SKU 的库存数量。"""
    try:
        variant = update_variant_stock(db, variant_id, payload.stock)
        return VariantRead.model_validate(variant)
    except VariantNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# products_router: APIRouter('/api/v1/products', 5 个接口) -> 商品模块路由列表
# _admin: User(id=1, is_admin=True) -> 用来挡住普通用户的管理员守门参数
# ProductListResponse: {'items': [...], 'total': 25, 'page': 1, 'page_size': 20} -> 分页 JSON
