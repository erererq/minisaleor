# 🟥 [HAND-WRITE] 本文件是核心业务回归测试，需围绕你自己的业务场景与边界情况亲手编写。

# 引入 TestClient 类型标注，供下列全部用户模块测试用例发起模拟 HTTP 请求。
from fastapi.testclient import TestClient


# 测试 1：验证正常注册链路（含邮箱归一化、默认角色、以及最重要的敏感字段脱敏）。
def test_register_user_success(client: TestClient) -> None:
    # 故意传大写字母 A，验证 service.py 是否做了大小写规范化；json= 自动按 JSON 传给 UserRegister。
    response = client.post(
        "/api/v1/auth/register",
        json={
            "email": "Alice@example.com",
            "password": "secret123",
            "full_name": "Alice",
        },
    )
    # print(response.status_code) -> 201（对应 router.py:register 显式设置的 REST 创建成功状态码）。
    assert response.status_code == 201
    # print(data) -> {'id': 1, 'email': 'alice@example.com', 'full_name': 'Alice',
    #  'is_active': True, 'is_admin': False, 'created_at': '2026-11-29T08:00:00Z'}
    data = response.json()
    # 验证 service.py:create_user 确实把邮箱统一转成了小写存储并返回（'alice@example.com'）。
    assert data["email"] == "alice@example.com"
    # 验证昵称完整保留为 'Alice'。
    assert data["full_name"] == "Alice"
    # 验证新注册账号默认处于启用状态 True。
    assert data["is_active"] is True
    # 【通用规则】安全回归：确保新注册用户默认绝不是管理员（False），防止越权注册漏洞。
    assert data["is_admin"] is False
    # 【通用规则】关键安全回归断言：防止以后有人误把 UserRead 改漏，导致密码字段泄露。
    assert "hashed_password" not in data
    assert "password" not in data


# 测试 2：验证重复邮箱注册能被优雅拦截成 400（而不是炸出 500 数据库异常）。
def test_register_duplicate_email_fails(client: TestClient) -> None:
    # 准备同一份普通 dict 注册请求体，用来连发两次测试查重。
    payload = {
        "email": "bob@example.com",
        "password": "secret123",
        "full_name": "Bob",
    }
    # 第一次注册时内存库 users 表为空，应正常落库返回 201。
    first = client.post("/api/v1/auth/register", json=payload)
    assert first.status_code == 201

    # 重点验证：router.py 是否正确接住 EmailAlreadyExistsError 并转成 400（没接住会炸 500）；
    # print(second.json()) -> {'detail': '该邮箱已被注册'}。
    second = client.post("/api/v1/auth/register", json=payload)
    assert second.status_code == 400


# 测试 3：串联“注册 -> 登录换 Token -> 凭 Token 访问受保护接口 /me”完整主链路。
def test_login_success_and_get_me(client: TestClient) -> None:
    # 【通用规则】每条用例跑在全新空内存库，不能指望前面用例注册的账号还存在（保证用例可单独重跑）。
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "carol@example.com",
            "password": "secret123",
            "full_name": "Carol",
        },
    )

    # 【仅此特例】这里必须传 data=（form-data 表单）而不是上面的 json=！
    # 因为 router.py:login 用的是 OAuth2PasswordRequestForm，传 json= 会直接被拦截报 422。
    login_response = client.post(
        "/api/v1/auth/login",
        data={"username": "carol@example.com", "password": "secret123"},
    )
    # print(login_response.status_code) -> 200（int）。
    assert login_response.status_code == 200
    # print(token_data) -> {'access_token': 'eyJhbGciOi...', 'token_type': 'bearer'}（普通 dict）。
    token_data = login_response.json()
    # 验证符合 OAuth2 规范返回的 "bearer" 类型。
    assert token_data["token_type"] == "bearer"
    # 确认拿到了非空 JWT 字符串（等价于 bool(token_data['access_token']) == True）。
    assert token_data["access_token"]

    # 【通用规则】携带 JWT 必须拼成 `Authorization: Bearer <token>`，少一个空格或前缀都会 401。
    me_response = client.get(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    # 确认 deps.py:get_current_user 验签并查库放行，返回 200。
    assert me_response.status_code == 200
    # print(me_data) -> {'id': 1, 'email': 'carol@example.com', 'full_name': 'Carol', ...}
    me_data = me_response.json()
    assert me_data["email"] == "carol@example.com"
    assert me_data["full_name"] == "Carol"





# 测试 4：验证密码错误时被 authenticate_user + router.py:login 准确拦截成 401。
def test_login_wrong_password_returns_401(client: TestClient) -> None:
    # 先在当前用例的空内存库里注册 Dave。
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "dave@example.com",
            "password": "secret123",
            "full_name": "Dave",
        },
    )

    # 用正确邮箱 + 错误密码发起登录请求。
    response = client.post(
        "/api/v1/auth/login",
        data={"username": "dave@example.com", "password": "wrong-password"},
    )
    # print(response.status_code) -> 401（不会是 200 或 500）。
    assert response.status_code == 401


# 测试 5：验证未登录或拿假 Token 访问受保护接口，都会被 deps.py:get_current_user 拦截成 401。
def test_get_me_without_or_invalid_token_returns_401(client: TestClient) -> None:
    # 情况 A：完全不带 Authorization 头，应由 oauth2_scheme 直接挡成 401。
    no_token_response = client.get("/api/v1/users/me")
    assert no_token_response.status_code == 401

    # 情况 B：带伪造的假 Token，应由 decode_access_token 返回 None
    # 并被 get_current_user 拦成 401（{'detail': '无法验证登录凭证'}）。
    bad_token_response = client.get(
        "/api/v1/users/me",
        headers={"Authorization": "Bearer invalid.token.value"},
    )
    assert bad_token_response.status_code == 401


def test_update_name_with_token(client:TestClient)->None:
    client.post(
        "/api/v1/auth/register",
        json={
            "email": "carol@example.com",
            "password": "secret123",
            "full_name": "Carol",
        },
    )

    login_response = client.post(
        "/api/v1/auth/login",
        data={"username": "carol@example.com", "password": "secret123"},
    )
    # print(login_response.status_code) -> 200（int）。
    assert login_response.status_code == 200
    # print(token_data) -> {'access_token': 'eyJhbGciOi...', 'token_type': 'bearer'}（普通 dict）。
    token_data = login_response.json()

    first_token_response=client.patch(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
        json={
            "full_name":"Alice"
        }
    )

    assert first_token_response.status_code == 200
    token_name_data = first_token_response.json()
    assert token_name_data["full_name"] == "Alice"

    second_me_response = client.get(
            "/api/v1/users/me",
            headers={"Authorization": f"Bearer {token_data['access_token']}"},
    )
    second_me_data = second_me_response.json()
    assert second_me_data["full_name"] == "Alice"

    second_token_response=client.patch(
        "/api/v1/users/me",
        json={"full_name":"Alice"}
    )
    assert second_token_response.status_code == 401

    blank_response = client.patch(
        "/api/v1/users/me",
        headers={"Authorization": f"Bearer {token_data['access_token']}"},
        json={"full_name": "   "},
    )
    assert blank_response.status_code == 422



# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# data（注册返回）: {'id': 1, 'email': 'alice@example.com', ...}（无密码） -> 脱敏用户信息 dict
# second（重复注册）: status_code=400, {'detail': '该邮箱已被注册'} -> 业务错误 JSON dict
# token_data: {'access_token': 'eyJ...', 'token_type': 'bearer'} -> 登录凭证 dict
# me_data: {'id': 1, 'email': 'carol@example.com', 'full_name': 'Carol', ...} -> 当前用户 dict
