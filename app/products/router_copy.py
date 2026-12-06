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
    Product,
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

products_router = APIRouter(prefix="/api/v1/products",tags=["products"])

@products_router.post(
    "",
    response_model=ProductRead,
    status_code=status.HTTP_201_CREATED,
    summary="创建商品（仅限管理员）",
    dependencies=[Depends(get_current_admin)]
)
def create_product_endpoint(
    payload:ProductCreate,
    db:Annotated[Session,Depends(get_db)],
)->ProductRead:
    """管理员创建新商品及初始 SKU 变体。"""
    try:
        product=create_product(db,payload)
        return ProductRead.model_validate(product)
    except (ProductSlugExistsError,VariantSkuExistsError) as exc:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc

@products_router.get(
    "",
    response_model=ProductListResponse,
    summary="商品列表（搜索与分页）",
)
def list_products_endpoint(
    db:Annotated[Session,Depends(get_db)],
    keyword:str|None=None,
    page:Annotated[int,Query(ge=1)]=1,
    page_size:int=Query(default=20,ge=1,le=100),
)->ProductListResponse:
    """公开查询已上架商品，支持按名称关键词搜索与分页。"""
    items,total=list_products(
        db,
        keyword=keyword,
        only_published=True,
        page=page,
        page_size=page_size,
    )
    return ProductListResponse(
        items=[ProductRead.model_validate(item) for item in items],
        total=total,
        page=page,
        page_size=page_size
    )

@products_router.get(
    "/{product_id}",
    response_model=ProductRead,
    summary="获取商品详情",
)
def get_product_detail(
    product_id:int,
    db:Annotated[Session,Depends(get_db)],
)->ProductRead:
    """根据商品 ID 获取已上架商品及其规格变体。"""
    try:
        product=get_product_by_id(db,product_id,include_unpublished=False)
        return ProductRead.model_validate(product)
    except ProductNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            datail=str(exc),
        ) from exc


@products_router.post(
    "/{product_id}/variants",
    response_model=VariantRead,
    status_code=status.HTTP_201_CREATED,
    summary="新增商品规格 SKU（仅管理员）",
    dependencies=[Depends(get_current_admin)]
)
def add_variant_endpoint(
    product_id:int,
    payload:VariantCreate,
    db:Annotated[Session,Depends(get_db)]
)->VariantRead:
    """管理员为已有商品添加新的 SKU 变体。"""
    try:
        variant = add_variant(db,product_id,payload)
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

@products_router.patch(
    "/variants/{variant_id}/stock",
    response_model=VariantRead,
    summary="调整 SKU 库存（仅管理员）",
    dependencies=[Depends(get_current_admin)]
)
def update_variant_stock_endpoint(
    variant_id:int,
    payload:VariantStockUpdate,
    db:Annotated[Session,Depends(get_db)],
)->VariantRead:
    """管理员更新指定 SKU 的库存数量。"""
    try:
        variant = update_variant_stock(db,variant_id,payload.stock)
        return VariantRead.model_validate(variant)
    except VariantNotFoundError as exc:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail=str(exc),
        ) from exc