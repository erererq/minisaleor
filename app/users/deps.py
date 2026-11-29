# 🟩 [TEMPLATE] 本文件是 JWT 鉴权依赖固定模板，理解链路原理后跨项目直接复用微调即可。

# 【框架语法糖】引入 Annotated 配合 Depends 写依赖注入；删了无法用现代 FastAPI 签名写法。
from typing import Annotated

# 引入 Depends（依赖注入）、HTTPException（抛 HTTP 错误）、status（状态码常量）；删了无法鉴权报错。
from fastapi import Depends, HTTPException, status

# 引入 OAuth2PasswordBearer 自动提取请求头 Bearer Token；删了则无法解析登录态。
from fastapi.security import OAuth2PasswordBearer

# 【可选规范】引入 Session 类型注解，给下面的 db 参数提供数据库会话代码补全。
from sqlalchemy.orm import Session

# 跨文件引入 app/core/database.py:get_db，让鉴权函数自己能去数据库查用户状态。
from app.core.database import get_db

# 跨文件引入 app/core/security.py:decode_access_token，用来验签并解析 JWT 里的用户 ID。
from app.core.security import decode_access_token

# 跨文件引入 User ORM 模型，用来标注 get_current_user 返回值的类型。
from app.users.models import User

# 跨文件引入 users/service.py:get_user_by_id，拿着 JWT 解出的 ID 回库捞真实用户。
from app.users.service import get_user_by_id

# 【仅此特例】OAuth2 协议规定要告知文档登录地址：tokenUrl 必须对齐 users/router.py:login；
# 删了这行，Swagger /docs 右上角 Authorize 小锁弹窗会消失，请求头 Bearer Token 也无法自动截取。
# 等价逻辑：从请求头字典取 headers['Authorization']（如 'Bearer eyJ...'）并自动砍掉 'Bearer '。
oauth2_scheme = OAuth2PasswordBearer(tokenUrl="/api/v1/auth/login")
# print("看看这个：",oauth2_scheme)


# 【通用规则】把“验 Token + 查当前用户”抽成可复用依赖，
# 避免在 30 个受保护接口里复制粘贴 30 遍鉴权代码。
# 谁调用它：users/router.py:read_current_user（以后商品发布、购物车、下单接口也靠它鉴权）。
def get_current_user(
    # 【框架语法糖】Annotated[类型, Depends(...)] 是 FastAPI 官方推荐的现代依赖注入写法；
    # print(token) -> 'eyJhbGciOi...'（str）；缺请求头时 FastAPI 直接拦成 401，进不到函数体。
    token: Annotated[str, Depends(oauth2_scheme)],
    # 复用本次请求的 get_db()：print(db) -> <Session active=True>（同一请求内会话共享）。
    db: Annotated[Session, Depends(get_db)],
) -> User:
    """从 Bearer Token 解析当前登录用户，供受保护接口通过 Depends() 注入使用。"""
    # 提前造好统一 401 异常，保证不管 Token 过期、篡改还是账号被封，对外报错口径完全一致。
    # 最终发回给客户端的 HTTP 响应等价于：状态码 401 + JSON {'detail': '无法验证登录凭证'}。
    credentials_exception = HTTPException(
        # 身份凭证无效统一用 401 Unauthorized（不要和“没权限”的 403 混用）。
        status_code=status.HTTP_401_UNAUTHORIZED,
        # 给前端看的可读错误说明（不暴露内部是“签名错”还是“用户不存在”）。
        detail="无法验证登录凭证",
        # 【仅此特例】HTTP RFC 7235 规定：只有返回 401 时必须带 WWW-Authenticate 响应头，
        # 就像门卫拦下你说“无票禁入”时必须顺手写明“请出示 Bearer 门票”；400/403/404 都不需要带它。
        headers={"WWW-Authenticate": "Bearer"},
    )

    # 跨文件调用 security.py:decode_access_token；
    # print(subject) -> 合法返回 '1'（str），过期或伪造返回 None，由下面接住并抛 401。
    subject = decode_access_token(token)
    # 验签失败或 Token 过期时立刻中断，抛出 401。
    if subject is None:
        raise credentials_exception

    # 【通用规则】虽自己签发的是数字 ID，仍要防恶意 Token 塞入非数字导致 int() 直接 500 崩溃。
    try:
        # JWT 里的 sub 只能是字符串，查主键前转回整数：print(user_id) -> 1（int）。
        user_id = int(subject)
    # 若转换失败（例如别人伪造了一个 sub="abc"），同样按凭证无效返回 401（from exc 保留异常链）。
    except ValueError as exc:
        raise credentials_exception from exc

    # 【通用规则】JWT 验签通过不代表账号还活着——万一用户刚被封号或注销，必须回库查一次最新状态。
    # print(user) -> User(id=1, email='carol@example.com', is_active=True) 或 None。
    user = get_user_by_id(db, user_id)
    # 用户已被物理删除或被管理员软禁用（is_active=False）时，一律拒绝放行。
    if user is None or not user.is_active:
        raise credentials_exception

    # 所有关口全部通过，把当前登录的 User 实例交给路由函数直接使用。
    return user


# 【通用规则】链式权限依赖：把“先验证是否登录”和“再验证是否管理员”拆开复用；
# 谁调用它：products/router.py 的商品发布、加 SKU、改库存 3 个后台管理接口。
def get_current_admin(
    # 【框架语法糖】先自动跑上面 get_current_user（没登录直接 401）；
    # print(current_user) -> User(id=1, email='admin@example.com', is_admin=True)
    current_user: Annotated[User, Depends(get_current_user)],
) -> User:
    """校验当前登录用户是否为管理员；非管理员拦截为 403 Forbidden。"""
    # 区分 401 与 403：401 是“没门票（未登录）”，403 是“有门票但级别不够（非管理员）”。
    if not current_user.is_admin:
        # 【仅此特例】403 代表已经认出你是谁但权限不够，因此不要带 WWW-Authenticate 头。
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="需要管理员权限",
        )
    return current_user


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# oauth2_scheme: 从 headers['Authorization'] 截取出的凭证抽取器 -> 请求头字符串提取函数
# token: 'eyJhbGciOiJIUzI1NiIs...' -> 砍掉 'Bearer ' 前缀后的 JWT str
# subject: '1' 或 None -> 解码出来的字符串 ID
# user_id: 1 -> 转回整数的主键 int
# user: User(id=1, email='carol@example.com', is_active=True) -> 数据库里活着的当前用户行
# get_current_admin: 检查 user.is_admin == True 的守门函数 -> 失败抛 403 的校验器
