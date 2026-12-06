# 🟥 [HAND-WRITE] Stage 3B（订单与事务防超卖 app/orders/）TDD 闯关验收测试！
# 本文件刻意不从 app.orders 导入任何代码，现在运行会是 7 个红灯；
# 你的任务是自己写出 app/orders/ 业务代码，把下面 7 关逐个刷成绿灯！
#
# === 你要实现的 3 个接口契约速查 ===
# 1. POST /api/v1/orders（需登录，无请求体——直接结算当前用户的购物车）
#    成功返回 201 Created：
#    OrderRead = {
#        "id": 1, "status": "pending", "total_amount": "918.00",
#        "created_at": "...", "items": [OrderItemRead, ...]
#    }
#    其中 OrderItemRead = {
#        "id": 1, "variant_id": 1, "sku": "KB-RED", "product_name": "机械键盘 K8",
#        "variant_name": "红轴", "unit_price": "299.50", "quantity": 2, "subtotal": "599.00"
#    }
#    空车 / 库存不足 / 车里有未上架商品 -> 一律回滚事务并抛业务异常转 400！
# 2. GET /api/v1/orders（需登录，按最新倒序返回当前用户自己的订单列表 list[OrderRead]）
# 3. GET /api/v1/orders/{order_id}（需登录，只能查自己的订单，别人订单或不存在统一 404）

# 引入 Decimal，精确校验订单单价快照、行小计和订单总金额。
from decimal import Decimal

# 引入 FastAPI 测试客户端，发起内存级模拟 HTTP 请求。
from fastapi.testclient import TestClient

# 引入 Session 类型标注，供第 5、6 关在测试库里直接修改商品上架状态和价格。
from sqlalchemy.orm import Session

# 跨文件引入已存在的商品模型（Stage 2 已建好，不依赖尚未写的 app.orders）。
from app.products.models import Product, ProductVariant


# 第 1 关：校验订单全部 3 个接口都必须登录（未带 Token 统一回 401）。
def test_orders_requires_login(client: TestClient) -> None:
    assert client.post("/api/v1/orders").status_code == 401
    assert client.get("/api/v1/orders").status_code == 401
    assert client.get("/api/v1/orders/1").status_code == 401


# 第 2 关：空购物车结算必须被拦截成 400（不能生成 0 元空订单）。
def test_create_order_with_empty_cart_returns_400(
    client: TestClient,
    user_token_headers: dict[str, str],
) -> None:
    response = client.post("/api/v1/orders", headers=user_token_headers)
    assert response.status_code == 400


# 第 3 关：正常下单主链路——生成订单快照 + 扣减各 SKU 库存 + 清空当前用户购物车。
def test_create_order_deducts_stock_and_clears_cart(
    client: TestClient,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    product = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "机械键盘 K8",
            "slug": "mech-k8",
            "is_published": True,
            "variants": [
                {"sku": "kb-red", "name": "红轴", "price": "299.50", "stock": 5},
                {"sku": "kb-blue", "name": "蓝轴", "price": "319.00", "stock": 3},
            ],
        },
    ).json()
    product_id = product["id"]
    red_id = product["variants"][0]["id"]
    blue_id = product["variants"][1]["id"]

    # 买家加购 2 个红轴 + 1 个蓝轴（总价应为 299.50 * 2 + 319.00 = 918.00）。
    client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": red_id, "quantity": 2},
    )
    client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": blue_id, "quantity": 1},
    )

    # 一键下单结算 -> 返回 201 + 完整订单及明细快照。
    order_resp = client.post("/api/v1/orders", headers=user_token_headers)
    assert order_resp.status_code == 201
    order = order_resp.json()
    assert "id" in order
    assert order["status"] == "pending"
    assert Decimal(order["total_amount"]) == Decimal("918.00")
    assert len(order["items"]) == 2

    # 按 sku 定位明细校验快照字段，不依赖列表返回顺序。
    items_by_sku = {item["sku"]: item for item in order["items"]}
    assert items_by_sku["KB-RED"]["product_name"] == "机械键盘 K8"
    assert items_by_sku["KB-RED"]["variant_name"] == "红轴"
    assert Decimal(items_by_sku["KB-RED"]["unit_price"]) == Decimal("299.50")
    assert items_by_sku["KB-RED"]["quantity"] == 2
    assert Decimal(items_by_sku["KB-RED"]["subtotal"]) == Decimal("599.00")
    assert Decimal(items_by_sku["KB-BLUE"]["subtotal"]) == Decimal("319.00")

    # 校验商品库存已被真实扣减：红轴 5->3，蓝轴 3->2。
    detail = client.get(f"/api/v1/products/{product_id}").json()
    variants_by_sku = {v["sku"]: v for v in detail["variants"]}
    assert variants_by_sku["KB-RED"]["stock"] == 3
    assert variants_by_sku["KB-BLUE"]["stock"] == 2

    # 校验下单后购物车已被清空。
    cart = client.get("/api/v1/cart", headers=user_token_headers).json()
    assert cart["items"] == []
    assert cart["total_quantity"] == 0


# 第 4 关（原子事务核心测试）：第 1 个商品库存够、第 2 个商品库存不够时，必须整单回滚！
# 绝不能出现“第 1 个商品库存被扣了、第 2 个报错失败”的脏状态！
def test_order_rolls_back_when_second_item_out_of_stock(
    client: TestClient,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    product = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "套装商品",
            "slug": "bundle-kit",
            "is_published": True,
            "variants": [
                {"sku": "ITEM-A", "name": "A款", "price": "100.00", "stock": 5},
                {"sku": "ITEM-B", "name": "B款", "price": "200.00", "stock": 3},
            ],
        },
    ).json()
    product_id = product["id"]
    vid_a = product["variants"][0]["id"]
    vid_b = product["variants"][1]["id"]

    # 买家分别加购 2 个 A 和 2 个 B。
    client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": vid_a, "quantity": 2},
    )
    client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": vid_b, "quantity": 2},
    )

    # 管理员突发把 B 的库存调低成 1（此时 A 够买 2 个，但 B 不够买 2 个）。
    patch_resp = client.patch(
        f"/api/v1/products/variants/{vid_b}/stock",
        headers=admin_token_headers,
        json={"stock": 1},
    )
    assert patch_resp.status_code == 200

    # 下单必须失败返回 400！
    order_resp = client.post("/api/v1/orders", headers=user_token_headers)
    assert order_resp.status_code == 400

    # 关键回滚断言：A 的库存必须依然是 5（绝对不能变成 3！），B 依然是 1。
    detail = client.get(f"/api/v1/products/{product_id}").json()
    variants_by_sku = {v["sku"]: v for v in detail["variants"]}
    assert variants_by_sku["ITEM-A"]["stock"] == 5
    assert variants_by_sku["ITEM-B"]["stock"] == 1

    # 订单表里没产生废单，购物车里的 4 件商品也依然保留。
    assert client.get("/api/v1/orders", headers=user_token_headers).json() == []
    cart = client.get("/api/v1/cart", headers=user_token_headers).json()
    assert cart["total_quantity"] == 4


# 第 5 关：加购后商家把商品下架了，结算下单时必须拦截为 400 且不扣库存。
def test_order_rejects_unpublished_product_in_cart(
    client: TestClient,
    db_session: Session,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    product_data = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "即将下架鼠标",
            "slug": "soon-offline-mouse",
            "is_published": True,
            "variants": [{"sku": "MS-OFF", "name": "黑色", "price": "99.00", "stock": 10}],
        },
    ).json()
    product_id = product_data["id"]
    vid = product_data["variants"][0]["id"]

    # 商品上架时加购成功。
    client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": vid, "quantity": 1},
    )

    # 随后商家把该商品下架（is_published = False）。
    product = db_session.get(Product, product_id)
    assert product is not None
    product.is_published = False
    db_session.commit()

    # 下单必须被拒绝（400），库存仍保持 10，订单列表仍为空。
    assert client.post("/api/v1/orders", headers=user_token_headers).status_code == 400
    variant = db_session.get(ProductVariant, vid)
    assert variant is not None
    assert variant.stock == 10
    assert client.get("/api/v1/orders", headers=user_token_headers).json() == []


# 第 6 关：订单快照保护——下单后商家改商品名和涨价，历史订单里的金额和名称绝不能跟着变！
def test_order_keeps_price_and_name_snapshot_after_product_changes(
    client: TestClient,
    db_session: Session,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    product_data = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "经典键盘",
            "slug": "classic-kb",
            "is_published": True,
            "variants": [{"sku": "KB-CLS", "name": "原版", "price": "200.00", "stock": 10}],
        },
    ).json()
    product_id = product_data["id"]
    vid = product_data["variants"][0]["id"]

    client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": vid, "quantity": 2},
    )
    created_order = client.post("/api/v1/orders", headers=user_token_headers).json()
    order_id = created_order["id"]

    # 模拟下单后商家改名并涨价到 350.00。
    product = db_session.get(Product, product_id)
    variant = db_session.get(ProductVariant, vid)
    assert product is not None and variant is not None
    product.name = "新款涨价键盘"
    variant.price = Decimal("350.00")
    db_session.commit()

    # 再查历史订单，里面的商品名、单价、小计、总价必须依然锁定在下单那一刻！
    history = client.get(f"/api/v1/orders/{order_id}", headers=user_token_headers)
    assert history.status_code == 200
    data = history.json()
    assert Decimal(data["total_amount"]) == Decimal("400.00")
    assert data["items"][0]["product_name"] == "经典键盘"
    assert Decimal(data["items"][0]["unit_price"]) == Decimal("200.00")
    assert Decimal(data["items"][0]["subtotal"]) == Decimal("400.00")


# 第 7 关：订单列表、详情与跨用户防越权隔离（别人查你的订单必须回 404）。
def test_list_and_detail_orders_prevent_cross_user_access(
    client: TestClient,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    product_data = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "鼠标垫",
            "slug": "mouse-pad",
            "is_published": True,
            "variants": [{"sku": "PAD-1", "name": "大号", "price": "59.00", "stock": 10}],
        },
    ).json()
    vid = product_data["variants"][0]["id"]

    client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": vid, "quantity": 1},
    )
    order_id = client.post("/api/v1/orders", headers=user_token_headers).json()["id"]

    # 本人可以查到 1 条订单列表以及该订单详情。
    my_list = client.get("/api/v1/orders", headers=user_token_headers)
    assert my_list.status_code == 200
    assert len(my_list.json()) == 1
    assert my_list.json()[0]["id"] == order_id
    assert client.get(f"/api/v1/orders/{order_id}", headers=user_token_headers).status_code == 200

    # 另一个账号（admin_token_headers 对应另一个 user_id）看不到该订单，查详情也必须 404。
    other_list = client.get("/api/v1/orders", headers=admin_token_headers)
    assert other_list.status_code == 200
    assert other_list.json() == []
    assert client.get(f"/api/v1/orders/{order_id}", headers=admin_token_headers).status_code == 404

    # 查不存在的订单 ID 返回 404。
    assert client.get("/api/v1/orders/99999", headers=user_token_headers).status_code == 404


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# OrderRead: {'id': 1, 'status': 'pending', 'total_amount': '918.00', 'items': [...]}
# OrderItemRead: {'id': 1, 'sku': 'KB-RED', 'unit_price': '299.50', 'subtotal': '599.00'}
