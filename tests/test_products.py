# 🟥 [HAND-WRITE] 本文件是 Stage 2 商品目录、SKU 变体、库存与管理员权限的回归测试。
# 采用行业标准 Pytest 夹具写法：直接把 client / user_token_headers / admin_token_headers
# 写进测试函数参数即可注入，零黑魔法！

# 引入 FastAPI 测试客户端类型标注，用于在内存里发起模拟 HTTP 请求。
from fastapi.testclient import TestClient


# 测试 1：校验权限守门——没登录返回 401，普通用户登录但没管理员权限返回 403。
# 【框架语法糖】pytest 按参数名自动从 conftest.py 注入 client 和普通买家请求头。
def test_create_product_requires_admin(
    client: TestClient,
    user_token_headers: dict[str, str],
) -> None:
    payload = {"name": "机械键盘", "slug": "mech-k8", "variants": []}

    # 情况 A：完全没带 Token -> 由 get_current_user 拦截返回 401。
    no_auth = client.post("/api/v1/products", json=payload)
    assert no_auth.status_code == 401

    # 情况 B：普通买家带着合法 Token -> 由 get_current_admin 拦截返回 403。
    forbidden = client.post("/api/v1/products", json=payload, headers=user_token_headers)
    assert forbidden.status_code == 403


# 测试 2：管理员一次性创建 SPU 主商品 + 2 个 SKU 变体（校验 slug 小写、SKU 大写、Decimal 价格）。
def test_admin_create_product_with_variants_success(
    client: TestClient,
    admin_token_headers: dict[str, str],
) -> None:
    response = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "Saleor 联名卫衣",
            "slug": "Saleor-Hoodie",
            "description": "纯棉重磅",
            "is_published": True,
            "variants": [
                {"sku": "hoodie-m", "name": "M 码", "price": "299.90", "stock": 15},
                {"sku": "hoodie-l", "name": "L 码", "price": "5999.90", "stock": 8},
            ],
        },
    )
    assert response.status_code == 201
    # print(data) -> {'id': 1, 'slug': 'saleor-hoodie', 'variants': [{'sku': 'HOODIE-M', ...}]}
    data = response.json()
    assert data["slug"] == "saleor-hoodie"
    assert len(data["variants"]) == 2
    assert data["variants"][0]["sku"] == "HOODIE-M"
    assert data["variants"][1]["price"] == "5999.90"
    assert data["variants"][1]["stock"] == 8


# 测试 3：校验 slug 重复、同请求内 SKU 重复、跨商品 SKU 重复均被拦截返回 400。
def test_create_product_duplicate_slug_or_sku_returns_400(
    client: TestClient,
    admin_token_headers: dict[str, str],
) -> None:
    # 先成功建一个主商品，占住 slug='keyboard-x' 和 sku='KB-X-1'。
    first = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "键盘 X",
            "slug": "keyboard-x",
            "variants": [{"sku": "KB-X-1", "name": "标准版", "price": "199.00", "stock": 10}],
        },
    )
    assert first.status_code == 201

    # 情况 A：重复 slug -> 400。
    dup_slug = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={"name": "键盘 X2", "slug": "Keyboard-X", "variants": []},
    )
    assert dup_slug.status_code == 400

    # 情况 B：同一次请求里自己写了两个重复 SKU -> 400。
    dup_in_payload = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "鼠标 Y",
            "slug": "mouse-y",
            "variants": [
                {"sku": "MS-1", "name": "黑", "price": "99.00", "stock": 5},
                {"sku": "ms-1", "name": "白", "price": "99.00", "stock": 5},
            ],
        },
    )
    assert dup_in_payload.status_code == 400

    # 情况 C：新商品抢用了前面商品已有的 SKU -> 400。
    dup_db_sku = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "鼠标 Z",
            "slug": "mouse-z",
            "variants": [{"sku": "kb-x-1", "name": "冲突版", "price": "99.00", "stock": 5}],
        },
    )
    assert dup_db_sku.status_code == 400


# 测试 4：校验公开列表自动过滤未上架商品、支持关键词搜索与精准分页。
def test_list_products_search_pagination_and_published_filter(
    client: TestClient,
    admin_token_headers: dict[str, str],
) -> None:
    # 建 3 个已上架键盘 + 1 个未上架隐藏键盘。
    for idx in range(1, 4):
        client.post(
            "/api/v1/products",
            headers=admin_token_headers,
            json={"name": f"机械键盘 V{idx}", "slug": f"kb-v{idx}", "is_published": True},
        )
    client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={"name": "内部未上架键盘", "slug": "kb-draft", "is_published": False},
    )

    # 公开列表必须看不到未上架商品，且 total=3；page_size=2 时第 1 页返回 2 条，第 2 页返回 1 条。
    page1 = client.get("/api/v1/products", params={"keyword": "键盘", "page": 1, "page_size": 2})
    assert page1.status_code == 200
    data1 = page1.json()
    assert data1["total"] == 3
    assert len(data1["items"]) == 2

    page2 = client.get("/api/v1/products", params={"keyword": "键盘", "page": 2, "page_size": 2})
    assert page2.status_code == 200
    assert len(page2.json()["items"]) == 1

    # 搜索不存在的关键词应返回空列表且 total=0。
    empty = client.get("/api/v1/products", params={"keyword": "显示器"})
    assert empty.status_code == 200
    assert empty.json()["total"] == 0
    assert empty.json()["items"] == []


# 测试 5：校验商品详情接口返回完整 SKU，未上架或不存在 ID 一律返回 404。
def test_get_product_detail_and_unpublished_returns_404(
    client: TestClient,
    admin_token_headers: dict[str, str],
) -> None:
    pub = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "显示器支架",
            "slug": "monitor-arm",
            "is_published": True,
            "variants": [{"sku": "ARM-01", "name": "单臂", "price": "199.00", "stock": 12}],
        },
    ).json()
    draft = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={"name": "草稿商品", "slug": "draft-item", "is_published": False},
    ).json()

    detail = client.get(f"/api/v1/products/{pub['id']}")
    assert detail.status_code == 200
    assert detail.json()["variants"][0]["sku"] == "ARM-01"

    assert client.get(f"/api/v1/products/{draft['id']}").status_code == 404
    assert client.get("/api/v1/products/99999").status_code == 404


# 测试 6：校验管理员给已有商品追加新 SKU（含重复 SKU 报 400、商品不存在报 404）。
def test_admin_add_variant_to_product(
    client: TestClient,
    admin_token_headers: dict[str, str],
) -> None:
    product = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={"name": "马克杯", "slug": "mug", "variants": []},
    ).json()

    added = client.post(
        f"/api/v1/products/{product['id']}/variants",
        headers=admin_token_headers,
        json={"sku": "mug-white", "name": "白色 350ml", "price": "49.00", "stock": 30},
    )
    assert added.status_code == 201
    assert added.json()["sku"] == "MUG-WHITE"

    dup = client.post(
        f"/api/v1/products/{product['id']}/variants",
        headers=admin_token_headers,
        json={"sku": "MUG-WHITE", "name": "重复款", "price": "49.00", "stock": 10},
    )
    assert dup.status_code == 400

    missing = client.post(
        "/api/v1/products/99999/variants",
        headers=admin_token_headers,
        json={"sku": "MUG-X", "name": "不存在", "price": "49.00", "stock": 10},
    )
    assert missing.status_code == 404


# 测试 7：校验管理员更新 SKU 库存、负数库存被 422 拦截、不存在变体返回 404。
def test_admin_update_variant_stock_and_reject_negative(
    client: TestClient,
    admin_token_headers: dict[str, str],
) -> None:
    product = client.post(
        "/api/v1/products",
        headers=admin_token_headers,
        json={
            "name": "鼠标垫",
            "slug": "desk-mat",
            "variants": [{"sku": "MAT-XL", "name": "超大号", "price": "69.00", "stock": 10}],
        },
    ).json()
    variant_id = product["variants"][0]["id"]

    updated = client.patch(
        f"/api/v1/products/variants/{variant_id}/stock",
        headers=admin_token_headers,
        json={"stock": 88},
    )
    assert updated.status_code == 200
    assert updated.json()["stock"] == 88

    negative = client.patch(
        f"/api/v1/products/variants/{variant_id}/stock",
        headers=admin_token_headers,
        json={"stock": -5},
    )
    assert negative.status_code == 422

    missing = client.patch(
        "/api/v1/products/variants/99999/stock",
        headers=admin_token_headers,
        json={"stock": 5},
    )
    assert missing.status_code == 404


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# user_token_headers: {'Authorization': 'Bearer eyJ...'} -> 普通买家鉴权请求头 dict
# admin_token_headers: {'Authorization': 'Bearer eyJ...'} -> 管理员鉴权请求头 dict
# data（建品返回）: {'id': 1, 'slug': 'saleor-hoodie', 'variants': [...]} -> 嵌套商品 JSON
# data1（分页返回）: {'items': [...], 'total': 3, 'page': 1, 'page_size': 2} -> 分页结果 dict
