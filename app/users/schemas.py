# 🟥 [HAND-WRITE] 本文件的 UserRegister / UserRead 需按业务字段手写（控制入参安检与脱敏）。
# 🟩 [TEMPLATE] 末尾的 TokenResponse 是 OAuth2 固定返回格式模板，一般不用自己改。

# 引入 datetime 类型，供下面 UserRead 标注 created_at 响应字段；删了会报 NameError。
from datetime import datetime

# 引入 Pydantic 基类、配置字典、邮箱校验器 EmailStr 和字段约束 Field；删了无法做入参安检。
from pydantic import BaseModel, ConfigDict, EmailStr, Field


# 【通用规则】把“进门入参”和“数据库表”拆开，脏数据在进业务层之前就会被 FastAPI 直接挡成 422。
# 谁调用它：users/router.py:register 和 users/service.py:create_user。
# print(payload.model_dump()) ->
# {'email': 'Alice@example.com', 'password': 'secret123', 'full_name': 'Alice'}
class UserRegister(BaseModel):
    """注册接口的入参校验模型（Schema）。"""

    # EmailStr 自动检查格式；删了改用 str 的话，前端传 "123" 也能注册进数据库。
    email: EmailStr
    # 用 Field 强制密码 6~128 位，把弱密码或超长恶意字符串挡在大门外（否则直接 422 拒绝）。
    password: str = Field(min_length=6, max_length=128)
    # 昵称选填（默认 ""），限制最长 100 字；不需要昵称时可删（需同步改 service.py）。
    full_name: str = Field(default="", max_length=100)


# 【通用规则】出口脱敏契约：故意不写 hashed_password，配合 router.py 的 response_model 拦截敏感列；
# 若图省事直接返回 ORM User 对象，会把密码哈希一起吐给前端。
# 谁调用它：users/router.py 的 /register 和 /me 接口。
# 最终序列化出的 JSON 字典长相（注意里面没有 hashed_password）：
# {'id': 1, 'email': 'alice@example.com', 'full_name': 'Alice',
#  'is_active': True, 'is_admin': False, 'created_at': '2026-11-29T08:00:00Z'}
class UserRead(BaseModel):
    """对外返回的用户信息模型。"""

    # 类比“只收名片不看工牌的保安”：Pydantic 默认只认识 dict，塞 SQLAlchemy User 对象会拒之门外。
    # 【框架语法糖】加上 from_attributes=True 后，才允许从 user.email 这类 ORM 对象属性直接读值；
    # 删了这行，router.py 里 `return user` 会直接报 ValidationError（500）。
    # print(model_config) -> {'from_attributes': True}（普通配置 dict）
    model_config = ConfigDict(from_attributes=True)

    # 下面这些字段就是“白名单”：只有列出来的字段才会序列化返回给前端，其余列一律过滤掉。
    id: int
    email: EmailStr
    full_name: str
    is_active: bool
    is_admin: bool
    created_at: datetime


class UserUpdate(BaseModel):
    model_config=ConfigDict(str_strip_whitespace=True)
    full_name:str=Field(min_length=1,max_length=100)

# 🟩 [TEMPLATE] OAuth2 固定模板：协议规定登录必须返回 access_token 和 token_type="bearer"，
# Swagger UI 的 Authorize 按钮靠这两个固定字段名识别令牌；谁调用它：users/router.py:login。
# print(resp.model_dump()) -> {'access_token': 'eyJhbGciOi...', 'token_type': 'bearer'}
class TokenResponse(BaseModel):
    """登录成功返回的 JWT 令牌结构。"""

    # 签发出的 JWT 字符串，前端后续需放在请求头 `Authorization: Bearer <token>` 中。
    access_token: str
    # 令牌类型固定为 "bearer"，改名会导致 Swagger UI 无法自动拼出正确的 Bearer 请求头。
    token_type: str = "bearer"




# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# UserRegister 实例: {'email': 'Alice@example.com', 'password': '...', ...} -> 入参安检 dict
# UserRead 输出 JSON: {'id': 1, 'email': 'alice@example.com', ...}（无密码列） -> 脱敏白名单 dict
# TokenResponse 实例: {'access_token': 'eyJ...', 'token_type': 'bearer'} -> 登录凭证 dict
