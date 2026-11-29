# Mini-Saleor（FastAPI 实战学习项目）

这是一个结合 **FastAPI 官方工程规范** 与 **Saleor 电商领域设计思想** 搭建的迷你电商后端项目，适合作为 Python/FastAPI 的第一个完整实战项目。

当前已完成：
- **Stage 1**：工程骨架 + 数据库迁移 + 用户注册/JWT 登录鉴权 + 自动化测试
- **Stage 2**：商品目录（SPU + SKU 两层建模）+ 库存管理 + 搜索分页 + 管理员权限校验

## 快速开始

在 `E:\project\fastapi-ecommerce-study\mini-saleor` 目录下执行以下命令：

### 1. 安装依赖（已使用 `uv` 初始化）
```bash
uv sync
```

### 2. 执行数据库迁移（生成本地 `mini_saleor.db`）
```bash
uv run alembic upgrade head
```

### 3. 启动本地开发服务器
```bash
uv run uvicorn app.main:app --reload
```

启动后打开浏览器访问交互式文档（Swagger UI）：
- API 文档：`http://127.0.0.1:8000/docs`
- 健康检查：`http://127.0.0.1:8000/health`

### 4. 运行自动化测试与代码检查
```bash
uv run pytest -v
uv run ruff check app tests
```

## 当前接口清单

### Stage 1：基础与用户认证
- `GET /health`：服务存活检查
- `POST /api/v1/auth/register`：用户注册
- `POST /api/v1/auth/login`：OAuth2 表单登录获取 JWT（Swagger 点右上角 `Authorize` 时，`username` 填邮箱）
- `GET /api/v1/users/me`：携带 Bearer Token 获取当前用户信息

### Stage 2：商品与库存（对标 Saleor `product` & `warehouse`）
- `POST /api/v1/products`：创建主商品（SPU）及初始规格变体（SKU）（仅管理员）
- `GET /api/v1/products`：公开分页搜索已上架商品（支持 `keyword`、`page`、`page_size`）
- `GET /api/v1/products/{product_id}`：公开获取已上架商品详情及旗下 SKU 列表
- `POST /api/v1/products/{product_id}/variants`：为已有商品追加新 SKU（仅管理员）
- `PATCH /api/v1/products/variants/{variant_id}/stock`：调整指定 SKU 库存（仅管理员）
