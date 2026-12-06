# 🟥 [HAND-WRITE] 本文件是核心纯业务逻辑层，每个业务动作（如后续下单扣库存）都需自己手写。

# 引入 SQLAlchemy 2.0 查询构造器 select；删了下面查邮箱语句会报 NameError。
from sqlalchemy import select

# 【可选规范】引入 Session 类型注解；删了函数参数类型不报错，但会失去 db.scalar/db.get 的代码补全。
from sqlalchemy.orm import Session

# 跨文件引入 app/core/security.py 的哈希与校验函数；删了无法加密或核对密码。
from app.core.security import hash_password, verify_password

# 跨文件引入 ORM 表模型 User，用于查询和构造待入库的新用户行。
from app.users.models import User

# 跨文件引入注册入参 Schema，约束 create_user 接收的数据格式。
from app.users.schemas import UserRegister,UserUpdate


# 类比“后厨厨师 vs 前台服务员”：后厨发现没米了只管喊“没米了”（纯业务异常），
# 至于跟客人赔礼还是免单（转成 HTTP 400），由前台 router.py 决定。
# 【通用规则】service 层绝对不引入 HTTPException，这样以后 CLI 脚本、定时任务、测试都能直接复用它。
# 谁抛出它：下方 create_user；谁来接住这个异常：users/router.py:register（捕获后转成 HTTP 400）。
class EmailAlreadyExistsError(Exception):
    """当注册邮箱已被占用时抛出的业务异常。"""


# 谁调用它：本文件的 create_user、authenticate_user；删了注册查重和登录都找不到用户。
# print(get_user_by_email(db, "Alice@example.com")) -> 命中返回 User(id=1, ...)，未命中返回 None
def get_user_by_email(db: Session, email: str) -> User | None:
    """按规范化后的小写邮箱查询用户。"""
    # 【可选规范】邮箱统一去空格转小写，防止 Alice@example.com 和 alice@example.com 算成两个账号。
    # print(str(stmt)) ->
    # 'SELECT users.id, users.email, ... FROM users WHERE users.email = :email_1'
    stmt = select(User).where(User.email == email.strip().lower())
    # db.scalar() 只取第一条 User 对象或返回 None（比老式 db.query().first() 更符合 2.0 规范）。
    return db.scalar(stmt)


# 谁调用它：users/deps.py:get_current_user；删了鉴权时拿不到当前用户。
# print(get_user_by_id(db, 1)) -> User(id=1, email='carol@example.com', ...) 或 None
def get_user_by_id(db: Session, user_id: int) -> User | None:
    """按主键 ID 查询用户。"""
    # db.get() 是按主键查单行最简写法，命中返回 User，查不到直接返回 None。
    return db.get(User, user_id)


# 谁调用它：users/router.py:register。
def create_user(db: Session, payload: UserRegister) -> User:
    """创建新用户并持久化到数据库。"""
    # print(normalized_email) -> 'alice@example.com'（普通 str）
    normalized_email = payload.email.strip().lower()
    # 【通用规则】先查重再抛业务异常；若省掉这步直接插库，
    # 会撞上 unique 约束直接炸出 500 IntegrityError。
    if get_user_by_email(db, normalized_email) is not None:
        # 抛出纯业务异常，交由外层 router.py:register 捕获并翻译成 HTTP 400。
        raise EmailAlreadyExistsError("该邮箱已被注册")

    # 在内存里拼好一条新 User 记录（此时尚未进库：print(user.id) -> None）。
    user = User(
        # 存规范化后的小写邮箱：'alice@example.com'。
        email=normalized_email,
        # 顺手去掉昵称首尾误敲的空格：'Alice'。
        full_name=payload.full_name.strip(),
        # 必须哈希后再存：'$argon2id$v=19$...'（绝不存明文）。
        hashed_password=hash_password(payload.password),
    )
    # Before -> After（返回 None）：把 user 放进当前事务“待提交列表”（类似 git add），
    # 此时磁盘库仍未变动。
    db.add(user)
    # Before -> After（返回 None）：正式执行 INSERT 提交事务；不写这句，函数结束连接一关数据白插了。
    db.commit()
    # 类比“去政务大厅交表领号”：提交（commit）后数据库才分配好自增 id 和 created_at，
    # Before -> After（返回 None）：执行前 user.id 为 None；执行后抄回内存，print(user.id) -> 1。
    # 【通用规则】数据库生成默认值的字段落库后，返回前务必 refresh。
    db.refresh(user)
    # 返回属性完整的新建 User 对象给 router.py（由 UserRead 过滤敏感列后返回前端）。
    return user


# 谁调用它：users/router.py:login。
# print(authenticate_user(db, ...)) -> 密码对返回 User(id=1, ...)，否则返回 None
def authenticate_user(db: Session, email: str, password: str) -> User | None:
    """校验邮箱和密码，验证通过返回 User 对象，否则返回 None。"""
    # 先按邮箱把用户捞出来：命中是 User(...)，查无此人是 None。
    user = get_user_by_email(db, email)
    # 【通用规则】“邮箱不存在”和“密码错”统一返回 None（外层统一回 401），防止黑客试探已注册邮箱。
    if user is None:
        return None
    # 调用 security.py:verify_password 核对明文密码与库里哈希（返回 True / False）。
    if not verify_password(password, user.hashed_password):
        return None
    # 邮箱存在且密码正确，把 User 对象交回 router.py:login 去签发 JWT。
    return user


def update_user_full_name(db: Session, user: User, payload: UserUpdate) -> User:
    user.full_name=payload.full_name.strip()
    db.commit()
    db.refresh(user)
    return user


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# stmt: 'SELECT users.id, ... WHERE users.email = :email_1' -> 组装好的 SQL 模板字符串
# normalized_email: 'alice@example.com' -> 清洗后的小写邮箱 str
# user（add 前 -> refresh 后）: User(id=None) -> User(id=1, ...) -> 待插入行变成库里真实行
# EmailAlreadyExistsError: 异常对象("该邮箱已被注册") -> 后厨喊出的纯业务报警信号
