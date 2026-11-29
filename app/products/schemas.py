# 🟥 [HAND-WRITE] 本文件定义商品与规格变体的进出门校验契约，需按业务字段需求手写。

# 引入 datetime 与 Decimal，保证金额入参/出参精确到分且不丢精度。
from datetime import datetime
from decimal import Decimal

# 引入 Pydantic 基类、配置字典与字段约束工具；删了无法在入口拦住负数价格/负数库存。
from pydantic import BaseModel, ConfigDict, Field


# 【通用规则】新增规格（SKU）的入参模型；谁调用它：ProductCreate 与 router.py:add_variant。
# print(v.model_dump()) ->
# {'sku': 'KB-K8-RED', 'name': '红轴版', 'price': Decimal('299.00'), 'stock': 50}
class VariantCreate(BaseModel):
    """创建规格变体（SKU）的入参模型。"""

    # SKU 编码必填，限制 2~64 字符；service 层还会统一转大写。
    sku: str = Field(min_length=2, max_length=64)
    # 规格名称必填（如 '红轴版' / '256G 黑色'）。
    name: str = Field(min_length=1, max_length=120)
    # 【通用规则】用 Decimal + ge=0 + 最多两位小数，入口直接把负数或三位小数挡成 422。
    price: Decimal = Field(ge=Decimal("0.00"), max_digits=10, decimal_places=2)
    # 库存默认 0，ge=0 禁止传入负数库存（传 -5 会直接被 FastAPI 挡成 422）。
    stock: int = Field(default=0, ge=0)


# 对外返回单个 SKU 的脱敏/序列化模型；谁调用它：ProductRead 与 router.py 的变体接口。
# 序列化出的 JSON 字典：
# {'id': 1, 'product_id': 1, 'sku': 'KB-K8-RED', 'name': '红轴版', 'price': '299.00', 'stock': 50}
class VariantRead(BaseModel):
    """对外返回的规格变体（SKU）模型。"""

    # 【框架语法糖】允许直接从 ORM ProductVariant 属性读值；删了 return variant 会报 500。
    model_config = ConfigDict(from_attributes=True)

    id: int
    product_id: int
    sku: str
    name: str
    price: Decimal
    stock: int
    created_at: datetime


# 专门给“调整库存”接口用的极简入参模型，只允许改 stock 一个字段，防止顺带误改价格。
# print(payload.model_dump()) -> {'stock': 80}
class VariantStockUpdate(BaseModel):
    """更新 SKU 库存数量的入参模型。"""

    # ge=0 在门口直接拦截负数库存（例如传 {"stock": -5} 直接返回 422）。
    stock: int = Field(ge=0)


# 创建主商品（SPU）入参模型，支持一次性连带传入多个初始 SKU 变体；
# 谁调用它：router.py:create_product_endpoint。
class ProductCreate(BaseModel):
    """创建主商品（SPU）的入参模型。"""

    name: str = Field(min_length=1, max_length=200)
    # 正则约束 slug 只能由字母、数字和短横线组成（如 'iphone-16'），空格或中文直接 422 拒绝。
    slug: str = Field(min_length=1, max_length=200, pattern=r"^[a-zA-Z0-9-]+$")
    description: str = Field(default="")
    is_published: bool = True
    # 【仅此特例】可变默认值（list）必须用 default_factory=list，否则所有请求会共享同一个列表！
    variants: list[VariantCreate] = Field(default_factory=list)


# 对外返回主商品及其下挂的全部 SKU 列表；谁调用它：router.py 的商品详情/创建/列表接口。
class ProductRead(BaseModel):
    """对外返回的主商品（含规格列表）模型。"""

    # 【框架语法糖】配合 service.py 的 selectinload(Product.variants)，自动把嵌套列表一起转成 JSON。
    model_config = ConfigDict(from_attributes=True)

    id: int
    name: str
    slug: str
    description: str
    is_published: bool
    created_at: datetime
    variants: list[VariantRead]


# 【通用规则】标准分页列表包装结构：前端做翻页组件必须同时拿到“本页数据 items”和“总条数 total”。
# print(resp.model_dump()) -> {'items': [...], 'total': 25, 'page': 1, 'page_size': 20}
class ProductListResponse(BaseModel):
    """分页商品列表响应模型。"""

    items: list[ProductRead]
    total: int
    page: int
    page_size: int


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# VariantCreate: {'sku': 'KB-RED', 'price': Decimal('299.00'), 'stock': 50} -> 规格入参 dict
# ProductCreate: {'name': '机械键盘', 'slug': 'mech-k8', 'variants': [...]} -> 嵌套建品 dict
# ProductRead: {'id': 1, 'slug': 'mech-k8', 'variants': [{'sku': ...}]} -> 嵌套输出 JSON
# ProductListResponse: {'items': [...], 'total': 25, 'page': 1, 'page_size': 20} -> 分页 dict
