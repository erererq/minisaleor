# 🟥 [HAND-WRITE] 本文件是业务接口路由层，路径、参数和异常翻译需按业务需求手写；
# 🟩 [TEMPLATE] 其中 login 的 OAuth2PasswordRequestForm 写法是框架固定套路，复用即可。

# 【框架语法糖】引入 Annotated 配合 Depends(...) 声明参数依赖。
from typing import Annotated

# 引入 APIRouter（路由分组）、Depends（依赖注入）、HTTPException（抛 HTTP 错误）、status（状态码）。
from fastapi import APIRouter, Depends, HTTPException, status

# 【仅此特例】引入 OAuth2 标准表单接收器（username + password），适配 Swagger 小锁弹窗登录。
from fastapi.security import OAuth2PasswordRequestForm

# 【可选规范】引入 Session 类型注解，给路由函数里的 db 参数提供类型提示。
from sqlalchemy.orm import Session

# 跨文件引入 app/core/database.py:get_db，为接口分配请求级数据库会话。
from app.core.database import get_db

# 跨文件引入 app/core/security.py:create_access_token，登录成功时签发 JWT。
from app.core.security import create_access_token

# 跨文件引入 users/deps.py:get_current_user，给需要登录才能访问的接口上锁。
from app.users.deps import get_current_user

# 跨文件引入 User ORM 模型，标注路由返回类型为 ORM 对象（外层再由 response_model 脱敏）。
from app.users.models import User

# 跨文件引入入参/出参 Schema（UserRegister 安检、UserRead 脱敏、TokenResponse 登录返回）。
from app.users.schemas import TokenResponse, UserRead, UserRegister,UserUpdate

# 跨文件引入 service.py 的纯业务逻辑函数和自定义业务异常 EmailAlreadyExistsError。
from app.users.service import EmailAlreadyExistsError, authenticate_user, create_user, update_user_full_name

# 【通用规则】按业务域拆分 APIRouter（类似存放子路径清单的路由表列表），避免全堆进 main.py。
# 谁调用它们：app/main.py 通过 app.include_router(...) 挂载进主应用；删了接口全部 404。
# 注册后 auth_router 内部路由列表：['/api/v1/auth/register', '/api/v1/auth/login']。
auth_router = APIRouter(prefix="/api/v1/auth", tags=["auth"])
# 注册后 users_router 内部路由列表：['/api/v1/users/me']。
users_router = APIRouter(prefix="/api/v1/users", tags=["users"])


# 注册路由装饰器：把下面函数绑定到 POST /api/v1/auth/register。
@auth_router.post(
    # 子路由后缀，会自动与上面 prefix 拼接成完整路径 /api/v1/auth/register。
    "/register",
    # 【框架语法糖】强制用 UserRead 过滤返回字段；删了它会把 User 表的 hashed_password 吐给前端！
    # 最终吐出 JSON：{'id': 1, 'email': 'alice@example.com', 'full_name': 'Alice', ...}
    response_model=UserRead,
    # 【可选规范】创建资源返回 201 Created（不写默认 200），符合 REST 语义。
    status_code=status.HTTP_201_CREATED,
    # 【可选规范】给 Swagger /docs 接口列表起个中文标题，方便联调辨认。
    summary="用户注册",
)
def register(
    # 请求体 JSON 会自动按 UserRegister 校验，print(payload.model_dump()) ->
    # {'email': 'Alice@example.com', 'password': 'secret123', 'full_name': 'Alice'}
    payload: UserRegister,
    # 自动注入本次请求的独立数据库会话（测试时会被 tests/conftest.py 替换成内存库）。
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """注册新用户，返回脱敏后的用户信息（不含密码哈希）。"""
    # 【通用规则】路由层充当“翻译官”：接住 service.py 抛出的纯业务异常 EmailAlreadyExistsError，
    # 翻译成前端能看懂的 HTTP 400；不捕获的话，Python 未处理异常会让接口直接炸出 500。
    try:
        # 委托 users/service.py:create_user，返回落库后的 User(id=1, email='alice@...', ...)。
        return create_user(db, payload)
    # 精准接住 service.py:create_user 抛出的邮箱冲突异常（str(exc) == '该邮箱已被注册'）。
    except EmailAlreadyExistsError as exc:
        # 转成 HTTP 400 返回（{'detail': '该邮箱已被注册'}）；from exc 保留原始堆栈便于排查。
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail=str(exc),
        ) from exc


# 登录路由装饰器：绑定到 POST /api/v1/auth/login（路径必须与 deps.py 里 tokenUrl 一致）。
@auth_router.post(
    "/login",
    # 约束响应结构为 {'access_token': 'eyJ...', 'token_type': 'bearer'}，匹配 OAuth2 规范。
    response_model=TokenResponse,
    # 【可选规范】Swagger 接口文档中文标题。
    summary="用户登录换取 JWT",
)
def login(
    # 🟩 [TEMPLATE] OAuth2 登录表单固定套路（表单字段 username + password）；
    # 故事：很多新人奇怪“明明用邮箱登录，参数名为什么叫 username、还要传表单而不是 JSON？”
    # 【仅此特例】2012 年 OAuth2 密码模式标准（RFC 6749）硬规定如此，Swagger 弹窗也只认它。
    # print(form_data.username) -> 'carol@example.com', print(form_data.password) -> 'secret123'
    form_data: Annotated[OAuth2PasswordRequestForm, Depends()],
    # 注入当前请求的数据库会话，用于核对账号密码。
    db: Annotated[Session, Depends(get_db)],
) -> TokenResponse:
    """使用 OAuth2 表单登录（Swagger /docs 里的 username 字段请填写注册邮箱）。"""
    # 委托 users/service.py:authenticate_user 核对账号，通过返回 User(id=1, ...)，失败返回 None。
    user = authenticate_user(db, email=form_data.username, password=form_data.password)
    # 邮箱不存在或密码错误统一返回 401，防止泄露“哪个邮箱注册过”。
    if user is None:
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="邮箱或密码错误",
            # 【仅此特例】401 必须带 WWW-Authenticate 响应头（见 deps.py 注释），下面 400 则不需要。
            headers={"WWW-Authenticate": "Bearer"},
        )
    # 密码对了但账号处于软禁用状态，拒绝发通行证，返回 400 提示已被禁用。
    if not user.is_active:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="用户已被禁用",
        )

    # 跨文件调用 security.py:create_access_token；sub 必须转成 str（'1'）。
    # print(access_token) -> 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9...'（str）
    access_token = create_access_token(subject=str(user.id))
    # 包装成标准 OAuth2 响应体返回：{'access_token': 'eyJ...', 'token_type': 'bearer'}。
    return TokenResponse(access_token=access_token)


# 受保护接口示范：绑定到 GET /api/v1/users/me，只有登录用户才能拿到自己的资料。
@users_router.get(
    "/me",
    # 用 UserRead 自动剔除 hashed_password 等内部字段。
    response_model=UserRead,
    # 【可选规范】Swagger 接口文档中文标题。
    summary="获取当前登录用户信息",
)
def read_current_user(
    # 【框架语法糖】只要参数声明 Depends(get_current_user)，不带合法 Token 就进不到函数体；
    # 进来了说明一定拿到了活着的 User(id=1, email='carol@example.com', ...)。
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """受保护接口示例：通过 Depends(get_current_user) 自动校验 JWT 并注入当前用户。"""
    # 直接把鉴权依赖捞出来的 User 返回，FastAPI 会套用 UserRead 序列化成脱敏 JSON。
    return current_user


@users_router.patch(
    "/me",
    response_model=UserRead,
    summary="修改名字"
)
def update_user_name(
    payload:UserUpdate,
    user:Annotated[User,Depends(get_current_user)],
    db:Annotated[Session,Depends(get_db)]
)->User:
    return update_user_full_name(db,user,payload)
    

# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# auth_router: APIRouter('/api/v1/auth', ['/register', '/login']) -> 认证子路由列表
# users_router: APIRouter('/api/v1/users', ['/me']) -> 用户子路由列表
# form_data.username: 'carol@example.com' -> 表单里的登录邮箱 str
# access_token: 'eyJhbGciOi...' -> 签发给前端的 JWT 通行证 str
