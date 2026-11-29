# 🟩 [TEMPLATE] 本文件是密码加密与 JWT 通行证通用工具模板，新项目直接复制复用即可。

# 引入 UTC 时区与时间计算工具；删了无法算 Token 过期时间（绝对别用已废弃的 utcnow）。
from datetime import UTC, datetime, timedelta

# 引入 PyJWT 库（注意安装包叫 pyjwt，导入名是 jwt）；删了无法签发和校验登录令牌。
import jwt

# 引入现代 pwdlib（内置 Argon2），替代已停止维护且在 Python 3.12+ 易报错的 passlib。
from pwdlib import PasswordHash

# 跨文件引入 app/core/config.py 的配置单例；删了拿不到签名密钥 secret_key 和算法名。
from app.core.config import settings

# 【通用规则】使用 Argon2 慢哈希+自动随机盐；不加盐或用 MD5 一旦拖库，用户密码会被秒破。
# 谁调用它：下方 hash_password 与 verify_password；等价于配置好加密规则的密码器对象。
password_hash = PasswordHash.recommended()


# 【通用规则】密码只能单向哈希存库；若存明文，数据库一旦泄露全站用户密码直接裸奔。
# 谁调用它：users/service.py:create_user。
# print(hash_password("secret123")) -> '$argon2id$v=19$m=65536,t=3,p=4$随机盐$哈希值'（str）
def hash_password(password: str) -> str:
    """将明文密码不可逆哈希后存储到数据库。"""
    # 每次调用都会混入不同的随机盐，算出不可逆的哈希串返回。
    return password_hash.hash(password)


# 谁调用它：users/service.py:authenticate_user；删了登录时无法校验密码对不对。
# print(verify_password("secret123", "$argon2id$...")) -> True；输错密码 -> False（普通 bool）
def verify_password(plain_password: str, hashed_password: str) -> bool:
    """校验用户输入的明文密码是否与数据库哈希匹配。"""
    # 自动从库里的 hashed_password 提取当年那份随机盐，重新算一遍看是否一致。
    return password_hash.verify(plain_password, hashed_password)


# 【通用规则】HTTP 天生“健忘”（无状态），登录成功后得发一张带防伪钢印的通行证（JWT），
# 以后每次请求带着它，服务端不用查会话表就能认出你是谁。
# 谁调用它：users/router.py:login。
# print(create_access_token("1")) -> 'eyJhbGciOiJIUzI1NiIsInR5cCI6IkpXVCJ9.eyJzdWIiOiIxIi...'
def create_access_token(subject: str, expires_delta: timedelta | None = None) -> str:
    """签发 JWT 访问令牌。"""
    # 【通用规则】必须用 UTC 当前时间加有效期，避免跨时区部署或夏令时出错。
    # print(expire) -> datetime(2026, 11, 29, 9, 0, 0, tzinfo=UTC)（当前 UTC + 60 分钟）
    expire = datetime.now(UTC) + (
        # 若调用方（如测试）传了自定义有效期就用它，否则用全局配置的默认分钟数。
        expires_delta
        if expires_delta is not None
        else timedelta(minutes=settings.access_token_expire_minutes)
    )
    # 组装 JWT 载荷普通字典：print(payload) -> {'sub': '1', 'exp': datetime(..., tzinfo=UTC)}
    payload = {
        # 【仅此特例】PyJWT 2.x 严格规定标准字段 sub 必须是字符串 str；
        # 若直接传整数 1，签发时不报错，但下面 jwt.decode() 验签时会直接抛 InvalidSubjectError！
        "sub": str(subject),
        # 【通用规则】必须设过期时间 exp，否则 Token 一旦被截获就能永久冒充该用户。
        "exp": expire,
    }
    # 用服务端私钥和 HS256 盖上防伪签名，返回三段式拼接字符串（header.payload.signature）。
    return jwt.encode(payload, settings.secret_key, algorithm=settings.jwt_algorithm)


# 谁调用它：users/deps.py:get_current_user（收到 None 后由它统一抛出 HTTP 401）。
# print(decode_access_token("eyJ...")) -> 合法返回 '1'（str），过期或伪造返回 None
def decode_access_token(token: str) -> str | None:
    """解析并验证 JWT 令牌；签名错误或已过期时返回 None。"""
    # 【通用规则】必须接住 InvalidTokenError，否则前端传过期/乱写的 Token 会直接让接口 500 崩溃。
    try:
        # 故事：早期 JWT 曾爆出著名的“alg=none 空印章漏洞”——黑客改头为不验签名就能伪造身份。
        # 【通用规则】这里显式传 algorithms=['HS256'] 死守算法白名单，彻底堵死算法降级攻击。
        # 解码成功时 print(payload) -> {'sub': '1', 'exp': 1795942800}（普通 dict）
        payload = jwt.decode(
            # 待验证的三段式 JWT 字符串。
            token,
            # 用与签发时完全相同的服务端私钥验签，只要被改过一个字节立刻抛异常。
            settings.secret_key,
            # 只允许配置里的算法列表 ['HS256']，拒绝任何其他算法头。
            algorithms=[settings.jwt_algorithm],
        )
    # 签名不对、Token 格式损坏、或超过 exp 时间都会落到这里。
    except jwt.InvalidTokenError:
        # 返回 None 通知上层 deps.py:get_current_user 拦截并抛出 HTTP 401。
        return None

    # 从解码后的字典安全取出用户 ID（用 .get 防止载荷里缺 sub 键时抛 KeyError）：'1' 或 None
    subject = payload.get("sub")
    # 统一转成 str 或返回 None，保证返回类型干净可预测。
    return str(subject) if subject is not None else None


# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# hash_password("secret123"): '$argon2id$v=19$...' -> 加了随机盐的单向密文 str
# verify_password(...): True / False -> 普通 bool 校验结果
# payload: {'sub': '1', 'exp': datetime(...)} -> 准备盖章的普通 dict
# create_access_token("1"): 'eyJhbGciOi...' -> 三段式防伪通行证 str
# decode_access_token(...): '1' 或 None -> 解出来的用户 ID str 或空值
