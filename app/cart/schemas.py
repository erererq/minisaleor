# 🟥 [HAND-WRITE] 本文件定义购物车接口的进出门契约（入参校验 + 实时算价出参），需按业务手写。

# 引入高精度 Decimal 计算金额；删了单价与总价失去精度保护。
from decimal import Decimal

# 引入 Pydantic 基类与字段约束工具 Field；删了无法在接口门口挡住 quantity <= 0。
from pydantic import BaseModel, Field


# 【通用规则】加购接口入参：只收用户知道、后端猜不到的两个数（绝不收 user_id，防越权！）。
# 谁调用它：cart/router.py:add_cart_item 与 cart/service.py:cart_add。
# print(payload.model_dump()) -> {'variant_id': 1, 'quantity': 2}
class CartItemAdd(BaseModel):
    """向购物车加入商品的入参模型。"""

    # 必须为正整数 ID（gt=0 直接把 0 或负数挡成 422）。
    variant_id: int = Field(gt=0)
    # 默认加 1 件，gt=0 在入口直接拦截 quantity=0 或 -1（返回 422）。
    quantity: int = Field(default=1, gt=0)


# 【可选规范】修改购物车单行数量的入参模型；谁调用它：cart/router.py:update_item_count。
# print(payload.model_dump()) -> {'quantity': 5}
class CartItemUpdate(BaseModel):
    """直接将某条购物车记录的数量修改为指定值。"""

    # 同样禁止改成 <= 0 的数量（想删掉应该调 DELETE，而不是改成 0）。
    quantity: int = Field(gt=0)


# 【通用规则】单条购物车明细出参：把多表字段（商品名、SKU 名、实时单价）与后端算好的小计一次拼齐。
# 谁调用它：cart/service.py:_to_cart_item_read、cart/router.py:add_cart_item & update_item_count。
# 序列化 JSON 长相：{'id': 1, 'variant_id': 1, 'sku': 'KB-RED', 'product_name': '机械键盘 K8',
# 'variant_name': '红轴', 'unit_price': '299.50', 'quantity': 2, 'subtotal': '599.00'}
class CartItemRead(BaseModel):
    """对外返回的单条购物车明细模型。"""

    # 明细行主键 id（前端点 [删除] 或 [改数量] 时靠它回传指认要操作哪一行）。
    id: int
    # 对应 SKU 主键（前端跳转商品页或点 [+] 继续加购时要用）。
    variant_id: int
    sku: str
    product_name: str
    variant_name: str
    # 实时读取自 ProductVariant.price（精确小数）。
    unit_price: Decimal
    quantity: int
    # 后端用 Decimal 算好的单行小计（unit_price * quantity）。
    subtotal: Decimal


# 【通用规则】整车汇总出参：把全部明细行与实时汇总件数/总价一次性打包给前端画购物车页。
# 谁调用它：cart/service.py:get_cart 与 cart/router.py:read_cart。
# 空车长相：{'items': [], 'total_quantity': 0, 'total_amount': '0.00'}
class CartRead(BaseModel):
    """对外返回的整车汇总模型。"""

    items: list[CartItemRead]
    total_quantity: int
    total_amount: Decimal


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# CartItemAdd: {'variant_id': 1, 'quantity': 2} -> 加购入参 dict
# CartItemUpdate: {'quantity': 5} -> 改数量入参 dict
# CartItemRead: {'id': 1, 'sku': 'KB-RED', 'unit_price': '299.50', ...} -> 明细 dict
# CartRead: {'items': [...], 'total_quantity': 4, 'total_amount': '1217.50'} -> 整车汇总 dict
