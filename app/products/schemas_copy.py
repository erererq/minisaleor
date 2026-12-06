from datetime import datetime
from decimal import Decimal

from pydantic import BaseModel, ConfigDict, Field


class VariantCreate(BaseModel):
    """创建规格变体（SKU）的入参模型。"""
    sku:str=Field(min_length=2,max_length=64)
    name:str=Field(min_length=1,max_length=120)
    price:Decimal=Field(ge=Decimal(0.00),max_digits=10,decimal_places=2)
    stock:int=Field(default=0,ge=0)

class VariantRead(BaseModel):
    """对外返回的规格变体（SKU）模型。"""
    model_config=ConfigDict(from_attributes=True)

    id:int
    produce_id:int
    sku:int
    name:str
    price:Decimal
    stock:int
    created_at:datetime

class VariantStockUpdate(BaseModel):
    """更新 SKU 库存数量的入参模型。"""
    stock:int=Field(ge=0)

class ProductCreate(BaseModel):
    """创建主商品（SPU）的入参模型。"""

    name:str=Field(min_length=1,max_length=200)
    slug:str =Field(min_length=1,max_length=200,pattern=r"^[a-zA-Z0-9-]+$")
    description:str=Field(default="")
    is_published:bool=True
    variants:list[VariantCreate]=Field(default_factory=list)

class ProductRead(BaseModel):
    model_config=ConfigDict(from_attributes=True)

    id: int
    name: str
    slug:str
    description:str
    is_published:bool
    created_at:datetime
    cariants:list[VariantRead]

class ProductListResponse(BaseModel):
    """分页商品列表响应模型。"""

    items:list[ProductRead]
    total:int
    page:int
    page_size:int
    
