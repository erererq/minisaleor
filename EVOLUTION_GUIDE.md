# 从零演变：为什么 `mini-saleor` 会长成现在这样？（v0 → v7）

很多新手刚看一个标准项目时会纳闷：“注册登录不就几十行代码吗，为什么拆出 `config.py`、`database.py`、`schemas.py`、`service.py`、`deps.py`、`alembic/`、`tests/` 这么多文件？哪一行能删、哪一行不能删？”

其实**没有哪个工程师第一天就写成这样**。每一层代码、甚至每一行看似“啰嗦”的参数，都是线上踩过坑、出过事故之后被迫长出来的。下面我们从最简单的 **15 行 `main.py`（v0）** 出发，看它每次遇到什么问题，才不得不演变出今天的 `mini-saleor`。

---

## v0：新手教程的 15 行单文件起点（一切问题的源头）

刚开始学 FastAPI 时，最常见的写法是这样：

```python
from fastapi import FastAPI

app = FastAPI()
fake_users = {}  # 存在内存里的假数据库

@app.post("/register")
def register(email: str, password: str):
    fake_users[email] = password
    return {"email": email, "password": password}
```

**跑起来很爽，但只要真正用起来立刻会连续翻车：**
1. 服务重启 / `--reload` 自动重载一下，注册过的用户**全部消失**；
2. 密码明文存在字典里，还直接返回给前端，**零安全性**；
3. 输入 `email="123"`、`password="1"` 也能注册成功，**毫无数据校验**；
4. 接口写到 10 个以后，所有代码全挤在一个 `main.py` 里，**改一处崩三处**。

于是我们开始一步步“救火”，每一次救火都诞生了你现在看到的对应文件。

---

## v1：重启数据全丢 + 密钥写死泄露 → 引入数据库、ORM 与配置分离

**对应文件**：`app/core/database.py`、`app/users/models.py`、`app/core/config.py`、`.env`、`.gitignore`

### 1. 解决“重启丢数据”：引入 SQLAlchemy ORM (`app/core/database.py` + `app/users/models.py`)
用真实数据库存用户，并用 ORM（`class User(Base)`）把表结构映射成 Python 类：
- **为什么 `app/users/models.py` 要写 `Mapped[...]` + `mapped_column(...)`？**
  这是 SQLAlchemy 2.0 写法，让编辑器提前知道 `user.id` 是 `int`、`user.email` 是 `str`，写错字段名还没运行就能标红。
- **为什么 `created_at` 必须写 `default=lambda: datetime.now(UTC)` 而不是 `default=datetime.now(UTC)`？**
  如果不加 `lambda`，`datetime.now(UTC)` 只会在**项目启动那一秒**执行一次，之后不管过了几天，所有新注册用户的 `created_at` 全是同一个时间！包一层 `lambda` 才能保证每插入一行重新取一次当前时间。

### 2. 解决“连接泄露与并发串台”：引入 `get_db()` 生成器依赖 (`app/core/database.py`)
如果不拆 `get_db()`，新手常犯两种错：
- 要么用**一个全局 `db = SessionLocal()`**：两个用户同时请求时共用同一个事务，A 报错 `rollback()` 会把 B 写一半的数据也回滚掉；
- 要么在每个接口里 `db = SessionLocal()` 但忘了关（或中途报错没执行到 `db.close()`）：请求一多，数据库连接池瞬间耗尽，整个服务卡死。

所以才诞生了这套标准写法：
```python
def get_db() -> Generator[Session, None, None]:
    db = SessionLocal()
    try:
        yield db      # 暂停并把独立会话交给本次 HTTP 请求
    finally:
        db.close()    # 不管接口成功还是抛异常，请求结束必回收连接
```
同时 `SessionLocal` 里设 `autocommit=False, autoflush=False`，是为了让多步业务操作（比如后面 Stage 3 下单：**创建订单 + 扣减库存**）能包在同一个事务里手动控制 `commit()`，不会执行到一半自动提交导致“订单生成了但库存没扣”。

### 3. 解决“SQLite 跨线程报错，但换 PostgreSQL 又报错”：条件化 `connect_args` (`app/core/database.py`)
FastAPI 的普通 `def` 路由会在线程池中执行，而 SQLite 驱动默认禁止在创建连接的线程之外使用该连接，直接跑会炸 `ProgrammingError: SQLite objects created in a thread can only be used in that same thread`。
但如果你把 `connect_args={"check_same_thread": False}` 写死，将来上线换成 PostgreSQL 时，PostgreSQL 驱动又不认识这个参数会直接启动失败。所以才有了这行条件判断：
```python
connect_args = {"check_same_thread": False} if settings.database_url.startswith("sqlite") else {}
```

### 4. 解决“密钥上传 GitHub 泄露 + 切环境要改代码”：引入 `Settings(BaseSettings)` (`app/core/config.py` + `.env`)
以前把数据库密码、JWT `secret_key` 写死在代码里，一不小心 `git push` 就全世界可见，而且本地用 SQLite、测试用测试库、线上用 PostgreSQL 还得反复改 `.py` 文件。
引入 `pydantic-settings` 后：
- `.env` 存本地真实密钥，`.gitignore` 把 `.env` 和 `*.db` 排除在 Git 之外，`.env.example` 只放模板占位；
- `Settings` 在导入时一次性读取并校验类型，全项目统一 `from app.core.config import settings`，做到**一份代码零修改跑通所有环境**。

---

## v2：返回密码哈希 + 脏数据冲垮业务 → 引入 Schema 契约与脱敏层

**对应文件**：`app/users/schemas.py`

到了 v1，如果路由直接接收裸参数并直接 `return user`（ORM 对象），立刻会出三个大问题：
1. **密码哈希直接返回给前端**：ORM `User` 对象里带有 `hashed_password` 列，直接返回等于把加密串暴露出去；
2. **脏数据直通业务层**：前端传 `email="abc"`、`password="1"` 都能走进数据库逻辑，最后还要自己写一大堆 `if len(password) < 6`；
3. **ORM 对象和 JSON 字典结构不完全一致**：Pydantic 默认只认 `dict`，直接塞一个 SQLAlchemy `User` 实例给它序列化会报错。

**于是被迫拆出 `schemas.py`，专门管“大门入口校验”和“大门出口脱敏”：**
- **`UserRegister`（进门安检）**：用 `EmailStr` 自动拦截非法邮箱，用 `Field(min_length=6, max_length=128)` 拦截过短/过长密码，不合法直接返回 `422`；
- **`UserRead`（出门脱敏）**：只列 `id, email, full_name, is_active, is_admin, created_at`，**故意不写 `hashed_password`**，配合路由的 `response_model=UserRead`，彻底堵死敏感字段泄露；
- **`model_config = ConfigDict(from_attributes=True)`**：就是告诉 `UserRead`“可以从 `user.email` 这种 ORM 属性读取数据，不一定非要传字典”。

---

## v3：明文密码拖库风险 + 每次请求都要重新登录 → 引入密码哈希与 JWT 链式鉴权

**对应文件**：`app/core/security.py`、`app/users/deps.py`

### 1. 解决“数据库被拖库就全员密码泄露”：`pwdlib` + Argon2 (`app/core/security.py`)
绝不能存明文，也不能用 MD5/SHA256（太快，很容易被彩虹表撞库），所以用 `PasswordHash.recommended()`（Argon2 慢哈希 + 每次自动加随机盐）。即使两个用户密码一样，库里存的哈希串也完全不同，而且**不可逆解密**，登录时只能用 `verify_password()` 重新算一遍做比对。

### 2. 解决“HTTP 无状态，服务端认不出你是谁”：JWT 签发与验签 (`app/core/security.py`)
HTTP 请求彼此独立，刚调完 `/login`，下一秒调 `/users/me` 服务端已经忘了你是谁。于是登录成功后由 `create_access_token()` 签发一张带防伪签名的“临时通行证（JWT）”：
- **`"sub": str(subject)`**：`sub` 存用户 ID，且 PyJWT 标准要求 `sub` 必须是字符串 `str`，传 `int` 会在验签时报错；
- **`"exp": expire`**：强制设过期时间（`datetime.now(UTC)`），防止 Token 泄露后永久有效；
- **`decode_access_token()` 里强制 `algorithms=[settings.jwt_algorithm]` + `try ... except jwt.InvalidTokenError`**：一是为了防止黑客把 Token 头改成 `alg=none` 绕过签名，二是避免前端传了个过期/乱写Token 时后端直接崩溃报 `500`。

### 3. 解决“每个接口都要复制粘贴一遍 Token 解析”：`OAuth2PasswordBearer` + `get_current_user` (`app/users/deps.py`)
如果项目有 30 个需要登录的接口（查资料、加购物车、下单、查订单……），不可能在 30 个路由函数里各抄一遍“取请求头 → 解 JWT → 查数据库 → 判 `is_active`”。
把鉴权抽成依赖函数 `get_current_user`，并声明 `oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")`：
- 以后任何接口只要参数加上 `current_user: Annotated[User, Depends(get_current_user)]`，就自动获得“拦截未登录 + 拦截已封禁账号 + 拿到当前用户对象”三大能力；
- 顺便点亮 Swagger `/docs` 页面右上角的 **`Authorize` 一键登录锁按钮**。

---

## v4：面条代码改不动 + 业务逻辑无法复用 → 按业务域与职责四层拆分

**对应文件**：`app/users/service.py`、`app/users/router.py`、`app/main.py`

如果把查重、哈希、入库、HTTP 状态码全写在路由函数里，很快会出现两个痛点：
1. **代码不可复用**：以后想写一个命令行脚本 `create_admin.py` 初始化管理员账号，或者在测试里直接造测试用户，总不能伪造一个 HTTP 请求去调路由吧？
2. **模块越加越乱**：电商项目后面还有商品、购物车、订单，全塞进 `main.py` 会变成上千行的巨无霸文件。

**于是演变出现在的分层边界：**
- **`app/users/`（按业务域拆包）**：用户自己的表、Schema、依赖、业务、路由全收在同一个文件夹里；以后 Stage 2 加商品只需新建 `app/products/`，互不污染。
- **`service.py`（纯业务层，不碰 HTTP）**：
  - 统一做 `email.strip().lower()` 规范化，防止 `Alice@example.com` 和 `alice@example.com` 被当成两个账号；
  - 先查重再插库，冲突时抛出纯 Python 自定义异常 `EmailAlreadyExistsError`，而不是在业务函数里写死 `HTTPException`；
  - 落库严格走 **`db.add(user)` → `db.commit()` → `db.refresh(user)`** 三步（不写 `db.refresh(user)` 的话，刚插入的 `user.id` 和 `user.created_at` 还是空的，返回 `UserRead` 时会缺字段或拿不到自增主键）。
- **`router.py`（薄 HTTP 翻译层）**：只负责接请求、调 `service`、把 `EmailAlreadyExistsError` 翻译成 `400`，把登录失败翻译成 `401`，把禁用的账号翻译成 `400`。
- **`main.py`（极简总装配台）**：只负责实例化 `app = FastAPI(...)`、挂一个不连库的 `/health` 存活探针，然后把 `auth_router`、`users_router` 插上去。

---

## v5：线上已有数据，加个字段不敢删库重建 → 引入 Alembic 版本化迁移

**对应文件**：`alembic.ini`、`alembic/env.py`、`alembic/versions/...`

很多新手只用 `Base.metadata.create_all(bind=engine)` 建表。它在第一天很省事，但**只要表已经存在**：
- 你给 `User` 模型加了一个 `phone` 字段，再跑 `create_all()` **什么都不会发生**（它不会帮你 `ALTER TABLE` 加列）；
- 如果为了加字段把整个数据库删掉重建，线上用户的账号、订单数据就全没了！

**因此必须引入 Alembic（数据库表结构的“Git 版本控制”）：**
- 每次改 `models.py`，执行 `alembic revision --autogenerate` 自动对比“代码里的模型”和“数据库当前的真实表”，生成可升级（`upgrade`）也可回滚（`downgrade`）的脚本；
- **`alembic/env.py` 里最容易踩坑的三行为什么不能删：**
  1. `from app.users import models as users_models  # noqa: F401`：哪怕代码里没直接用到这个变量名也必须导入！否则 Python 没加载 `models.py`，`Base.metadata` 就是空的，Alembic 会以为一张表都没有；
  2. `config.set_main_option("sqlalchemy.url", settings.database_url)`：复用 `.env` 配置，不用在 `alembic.ini` 里明文写数据库密码；
  3. `render_as_batch=True`：SQLite 原生不支持部分改表操作（如删列/改约束），开启 batch 模式后 Alembic 会自动用临时表迁移，保证 SQLite 和 PostgreSQL 都能平滑改表。

---

## v6：每次改完代码都要手点 Swagger，还把开发库写脏 → 引入隔离自动化测试

**对应文件**：`tests/conftest.py`、`tests/test_health.py`、`tests/test_users.py`

手测的痛苦在于：今天改了登录逻辑，你手点了登录没问题，但不知不觉把注册改挂了；而且每次测试注册都会往本地 `mini_saleor.db` 塞一堆 `test1@example.com` 垃圾数据，第二次跑同一套测试还会因为“邮箱已存在”失败。

**于是长出了 `tests/conftest.py` 这套隔离夹具：**
- **`TEST_DATABASE_URL = "sqlite://"`**：测试跑在纯内存数据库里，速度极快且完全不碰硬盘上的 `mini_saleor.db`；
- **`poolclass=StaticPool`（极关键，不可删）**：普通内存 SQLite 每个新连接都会开一个全新空库，加了 `StaticPool` 才会让建表连接和接口请求连接共享同一份内存库，否则测试必报 `no such table: users`；
- **`app.dependency_overrides[get_db] = override_get_db`**：利用 FastAPI 的依赖注入机制，在测试期间把 `get_db` 偷换成内存库会话，测试完立即 `clear()`；
- **`create_all` → `yield test_client` → `drop_all`**：保证每条 `test_*` 测试都从“一张干净的空表”开始，彼此彻底隔离。

---

## v7：全景演变速查表 & 下一步怎么生长？

| 阶段 | 新增/核心文件 | 解决什么“再不写就要出事”的问题？ | 如果删掉关键机制会怎样？ |
| :--- | :--- | :--- | :--- |
| **v1** | [config.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/core/config.py) | 密钥硬编码泄露、多环境切换困难 | 密钥进 Git 历史；切换数据库要改代码 |
| **v1** | [database.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/core/database.py) | 并发串事务、连接池打爆、SQLite 线程崩溃 | 高并发报错或直接耗尽连接卡死 |
| **v1** | [models.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/users/models.py) | 内存字典重启丢数据、时间戳冻结 | 数据不持久化；去掉 `lambda` 注册时间全一样 |
| **v2** | [schemas.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/users/schemas.py) | 密码哈希泄露、脏数据入库、ORM 序列化报错 | 敏感字段暴露给前端；删 `from_attributes=True` 报错 |
| **v3** | [security.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/core/security.py) | 拖库泄露明文密码、HTTP 无状态无法鉴权 | 密码裸奔；删 `str(subject)` 或算法限定会埋漏洞 |
| **v3** | [deps.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/users/deps.py) | 30 个接口重复写验 Token 逻辑 | 代码大量冗余；删 `OAuth2PasswordBearer` 丢失小锁登录 |
| **v4** | [service.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/users/service.py) / [router.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/users/router.py) / [main.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/app/main.py) | 逻辑绑定 HTTP 无法复用、单文件膨胀失控 | 重复邮箱插库炸 `500`；缺 `db.refresh` 拿不到新 ID |
| **v5** | [alembic/env.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/alembic/env.py) | 线上表加字段不敢删库重来 | 删模型导入后迁移工具检测不到任何表 |
| **v6** | [conftest.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/tests/conftest.py) / [test_users.py](file:///E:/project/fastapi-ecommerce-study/mini-saleor/tests/test_users.py) | 改代码回归靠人肉手点、污染开发库 | 删 `StaticPool` 报表不存在；删覆盖会污染 `mini_saleor.db` |

### 这套骨架为什么特别适合继续做电商（Stage 2/3 & 衔接 Saleor）？
你现在搭好的这套骨架，就像盖好了地基、水电和第一栋楼（`users`）：
- **Stage 2（商品目录与库存）**：不需要动地基，只需在 `app/` 下新建 `products/`，照着 `users/` 复制一遍 `models.py`、`schemas.py`、`service.py`、`router.py`，在 `alembic/env.py` 加一行模型导入、在 `main.py` 挂一行路由，就能平滑上线；
- **Stage 3（购物车与下单事务）**：因为 v1 就已经设好了 `autocommit=False` 事务控制，你才能在一个数据库事务里安全地完成“锁库存 + 扣库存 + 建订单”；
- **回头读 `saleor/saleor` 源码**：你会发现 Saleor 的 `saleor/account/`、`saleor/product/`、`saleor/checkout/`、`saleor/order/` 本质上也是把“模型、校验、业务服务、API 入口、迁移、测试”按这套思路拆得更细而已。
