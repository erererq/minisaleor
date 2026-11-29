# 🟩 [TEMPLATE] 基础存活探针测试模板，新项目直接保留微调即可。

# 引入 TestClient 类型标注；删了下面函数参数会报 NameError。
from fastapi.testclient import TestClient


# 【框架语法糖】参数名 client 必须与 tests/conftest.py 里的 @pytest.fixture 函数名完全一致，
# pytest 才会自动把建好内存库的 TestClient 塞进来；改错参数名会直接报 fixture not found。
def test_health_check(client: TestClient) -> None:
    # 向 app/main.py:health_check 发起内存级 GET 请求（不走真实网卡）。
    response = client.get("/health")
    # print(response.status_code) -> 200（int）；若 main.py 误删路由会变 404。
    assert response.status_code == 200
    # print(data) -> {'status': 'ok', 'app': 'Mini-Saleor API'}（普通 dict）。
    data = response.json()
    # 确认 status 精确等于 "ok"，防止以后改返回值结构把线上监控探针弄挂。
    assert data["status"] == "ok"
    # 确认响应带了 app 名称字段，方便多服务部署时核对有没有请求错进程。
    assert "app" in data


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# client: TestClient(app) -> 不用起 uvicorn 的内存浏览器客户端
# response.status_code: 200 -> HTTP 状态码 int
# data: {'status': 'ok', 'app': 'Mini-Saleor API'} -> 接口返回的普通 dict
