# 🟥 [HAND-WRITE] Stage 3A（购物车 app/cart/）TDD 闯关验收测试！
# 本文件刻意不从 app.cart 导入任何代码，现在运行会是 6 个红灯；
# 你的任务是自己写出 app/cart/ 业务代码，把下面 6 关逐个刷成绿灯！
#
# === 你要实现的 3 个接口契约速查 ===
# 1. POST /api/v1/cart/items（需登录）
#    入参 JSON：{"variant_id": 1, "quantity": 2}（quantity >= 1）
#    出参 JSON（201 或累加时 200/201）：
#    {"id": 1, "variant_id": 1, "sku": "KB-RED", "product_name": "...",
#     "variant_name": "...", "unit_price": "299.50", "quantity": 2, "subtotal": "599.00"}
# 2. GET /api/v1/cart（需登录）
#    出参 JSON（200）：
#    {"items": [...], "total_quantity": 2, "total_amount": "599.00"}
# 3. DELETE /api/v1/cart/items/{item_id}（需登录，只能删自己的条目，成功返回 204）

# 引入 Decimal，精确校验购物车单价、行小计和总金额（绝不用 float）。
from decimal import Decimal

# 引入 FastAPI 测试客户端，发起内存级模拟 HTTP 请求。
from fastapi.testclient import TestClient

# 引入 Session 类型标注，供第 6 关测试在内存库直接改商品价格以验证实时算价。
from sqlalchemy.orm import Session

# 跨文件引入已存在的 ProductVariant 模型（Stage 2 已建好，不依赖尚未写的 app.cart）。
from app.products.models import ProductVariant


# 第 1 关：校验购物车全部 3 个接口都必须登录（未带 Token 统一回 401）。
def test_cart_requires_login(client: TestClient) -> None:
    assert client.get("/api/v1/cart").status_code == 401
    add_resp = client.post("/api/v1/cart/items", json={"variant_id": 1, "quantity": 1})
    assert add_resp.status_code == 401
    assert client.delete("/api/v1/cart/items/1").status_code == 401


# 第 2 关：校验新用户打开空购物车时返回标准空结构，而不是 404 或报错。
def test_get_empty_cart(
    client: TestClient,
    user_token_headers: dict[str, str],
) -> None:
    response = client.get("/api/v1/cart", headers=user_token_headers)
    assert response.status_code == 200
    # print(data) -> {'items': [], 'total_quantity': 0, 'total_amount': '0.00'}
    data = response.json()
    assert data["items"] == []
    assert data["total_quantity"] == 0
    assert Decimal(data["total_amount"]) == Decimal("0.00")


# 第 3 关：加入不同 SKU、同 SKU 数量累加（靠 UniqueConstraint 防重复行）以及汇总算价。
def test_add_item_and_accumulate_quantity(
    client: TestClient,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    # 先由管理员建一个含 2 个 SKU 的已上架商品：红轴 299.50（库存 5）、蓝轴 319.00（库存 3）。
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
    red_id = product["variants"][0]["id"]
    blue_id = product["variants"][1]["id"]

    # 第一次把红轴加 2 件进购物车 -> 返回 201 + 完整行详情。
    first_add = client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": red_id, "quantity": 2},
    )
    assert first_add.status_code == 201
    item1 = first_add.json()
    assert "id" in item1
    assert item1["variant_id"] == red_id
    assert item1["sku"] == "KB-RED"
    assert item1["product_name"] == "机械键盘 K8"
    assert item1["variant_name"] == "红轴"
    assert Decimal(item1["unit_price"]) == Decimal("299.50")
    assert item1["quantity"] == 2
    assert Decimal(item1["subtotal"]) == Decimal("599.00")

    # 第二次再把同一个红轴加 1 件 -> 不应插入第 2 行，而是累加到 quantity=3（200 或 201 都认）。
    second_add = client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": red_id, "quantity": 1},
    )
    assert second_add.status_code in (200, 201)
    item1_updated = second_add.json()
    assert item1_updated["quantity"] == 3
    assert Decimal(item1_updated["subtotal"]) == Decimal("898.50")

    # 再加 1 件蓝轴（319.00）。
    third_add = client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": blue_id, "quantity": 1},
    )
    assert third_add.status_code == 201

    # 查看整车汇总：共 2 条记录、总件数 4、总价 898.50 + 319.00 = 1217.50。
    cart_resp = client.get("/api/v1/cart", headers=user_token_headers)
    assert cart_resp.status_code == 200
    cart = cart_resp.json()
    assert len(cart["items"]) == 2
    assert cart["total_quantity"] == 4
    assert Decimal(cart["total_amount"]) == Decimal("1217.50")


# 第 4 关：边界校验——数量 <= 0 返回 422；SKU 不存在或未上架返回 404；超库存返回 400。
def test_add_item_validation_and_stock_limit(
    client: TestClient,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    pub = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "限量鼠标",
            "slug": "limited-mouse",
            "is_published": True,
            "variants": [{"sku": "MS-LTD", "name": "黑色", "price": "199.00", "stock": 3}],
        },
    ).json()
    draft = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "未上架新品",
            "slug": "draft-product",
            "is_published": False,
            "variants": [{"sku": "DRAFT-1", "name": "测试款", "price": "99.00", "stock": 10}],
        },
    ).json()
    pub_vid = pub["variants"][0]["id"]
    draft_vid = draft["variants"][0]["id"]

    # 情况 A：quantity <= 0 应在 Schema 入口直接拦截为 422。
    assert (
        client.post(
            "/api/v1/cart/items",
            headers=user_token_headers,
            json={"variant_id": pub_vid, "quantity": 0},
        ).status_code
        == 422
    )
    assert (
        client.post(
            "/api/v1/cart/items",
            headers=user_token_headers,
            json={"variant_id": pub_vid, "quantity": -1},
        ).status_code
        == 422
    )

    # 情况 B：SKU 不存在或所属主商品未上架 -> 404。
    assert (
        client.post(
            "/api/v1/cart/items",
            headers=user_token_headers,
            json={"variant_id": 99999, "quantity": 1},
        ).status_code
        == 404
    )
    assert (
        client.post(
            "/api/v1/cart/items",
            headers=user_token_headers,
            json={"variant_id": draft_vid, "quantity": 1},
        ).status_code
        == 404
    )

    # 情况 C：单次加购超过库存（库存 3，一次加 4）-> 400。
    over_once = client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": pub_vid, "quantity": 4},
    )
    assert over_once.status_code == 400

    # 情况 D：分两次累加后超过库存（先加 2 成功，再加 2 变成 4 > 3）-> 400。
    ok_add = client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": pub_vid, "quantity": 2},
    )
    assert ok_add.status_code == 201
    over_accumulated = client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": pub_vid, "quantity": 2},
    )
    assert over_accumulated.status_code == 400


# 第 5 关：删除购物车项，并验证跨用户防越权（别人删你的购物车项必须回 404）。
def test_delete_cart_item_and_prevent_cross_user_delete(
    client: TestClient,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    product = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "数据线",
            "slug": "usb-cable",
            "is_published": True,
            "variants": [{"sku": "CABLE-1M", "name": "1米", "price": "29.00", "stock": 20}],
        },
    ).json()
    vid = product["variants"][0]["id"]

    # 普通买家加入购物车拿到 item_id。
    added = client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": vid, "quantity": 1},
    )
    assert added.status_code == 201
    item_id = added.json()["id"]

    # 另一个账号（admin_token_headers 对应另一个 user_id）尝试删除该条目 -> 必须返回 404！
    cross_user_delete = client.delete(
        f"/api/v1/cart/items/{item_id}",
        headers=admin_token_headers,
    )
    assert cross_user_delete.status_code == 404

    # 本人删除成功 -> 返回 204（No Content），且购物车变空。
    owner_delete = client.delete(
        f"/api/v1/cart/items/{item_id}",
        headers=user_token_headers,
    )
    assert owner_delete.status_code == 204

    cart = client.get("/api/v1/cart", headers=user_token_headers).json()
    assert cart["items"] == []
    assert cart["total_quantity"] == 0

    # 重复删除同一条目 -> 404。
    assert (
        client.delete(
            f"/api/v1/cart/items/{item_id}",
            headers=user_token_headers,
        ).status_code
        == 404
    )


# 第 6 关：验证购物车“不存历史价格快照”，商家调价后 GET /cart 必须自动同步最新价格！
def test_cart_reflects_live_variant_price(
    client: TestClient,
    db_session: Session,
    admin_token_headers: dict[str, str],
    user_token_headers: dict[str, str],
) -> None:
    product = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "降噪耳机",
            "slug": "anc-headphone",
            "is_published": True,
            "variants": [{"sku": "HP-BLK", "name": "黑色", "price": "200.00", "stock": 10}],
        },
    ).json()
    vid = product["variants"][0]["id"]

    # 加购 2 件时单价 200.00，总价 400.00。
    client.post(
        "/api/v1/cart/items",
        headers=user_token_headers,
        json={"variant_id": vid, "quantity": 2},
    )
    before = client.get("/api/v1/cart", headers=user_token_headers).json()
    assert Decimal(before["total_amount"]) == Decimal("400.00")

    # 模拟后台降价：用 db_session 直接把数据库里该 SKU 单价改成 150.00。
    variant = db_session.get(ProductVariant, vid)
    assert variant is not None
    variant.price = Decimal("150.00")
    db_session.commit()

    # 再次查看购物车时，单价与总价必须自动反映最新 150.00 * 2 = 300.00。
    after = client.get("/api/v1/cart", headers=user_token_headers).json()
    assert Decimal(after["items"][0]["unit_price"]) == Decimal("150.00")
    assert Decimal(after["total_amount"]) == Decimal("300.00")


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# item1: {'id': 1, 'variant_id': 1, 'sku': 'KB-RED', 'quantity': 2, 'subtotal': '599.00'}
# cart: {'items': [...], 'total_quantity': 4, 'total_amount': '1217.50'} -> 整车汇总 dict
