# 🟩 [TEMPLATE] 本文件外层 Settings 壳子与读取规则为跨项目通用模板；
# 🟥 [HAND-WRITE] Settings 类里的具体业务配置字段需按项目需求自行增减。

# 【通用规则】引入 BaseSettings（自动读 .env 并做类型校验）和 SettingsConfigDict（规则字典）；
# 删了这行下面 Settings 类会报 NameError，也无法从环境变量读取配置。
from pydantic_settings import BaseSettings, SettingsConfigDict


# 【通用规则】把密钥和环境差异从代码抽离到 .env；若直接写死在代码里，推上 GitHub 就会泄密。
# 类比：把各环境配置装进一张只读“全局字典”；谁调用它：下方 settings 单例在启动时实例化。
class Settings(BaseSettings):
    """全局应用配置。"""

    # 【框架语法糖】pydantic-settings v2 的固定配置入口；删了它就不会去读项目根目录的 .env。
    # 内存等价长相：{'env_file': '.env', 'env_file_encoding': 'utf-8', 'extra': 'ignore'}。
    model_config = SettingsConfigDict(
        # 指定自动加载根目录 .env 文件；删了本地开发只能靠系统环境变量，读不到 .env。
        env_file=".env",
        # 指定 UTF-8 解码 .env；Windows 默认有时走 GBK，删了遇到中文注释可能乱码报错。
        env_file_encoding="utf-8",
        # 【可选规范】遇到 .env 里未声明的多余变量直接跳过，防止共用配置文件时启动报 Extra 错。
        extra="ignore",
    )

    # print(settings.app_name) -> 'Mini-Saleor API'（普通 str）；
    # 谁调用它：main.py（Swagger 标题与 /health 返回值）；删了启动就会报 AttributeError。
    app_name: str = "Mini-Saleor API"
    # 【可选规范】print(settings.debug) -> True（普通 bool 开关）；上线在 .env 改为 False。
    debug: bool = True
    # 【通用规则】print(settings.database_url) -> 'sqlite:///./mini_saleor.db'（普通 str）；
    # 谁调用它：database.py 与 alembic/env.py 靠它连库；上线改 .env 换 PostgreSQL 即可。
    database_url: str = "sqlite:///./mini_saleor.db"
    # 【通用规则】print(settings.secret_key) -> 'dev-only-change-me-...'（防伪私钥 str）；
    # 谁调用它：app/core/security.py；生产必须在 .env 换随机长串，否则谁都能伪造 Token。
    secret_key: str = "dev-only-change-me-to-a-long-random-secret-key-at-least-32-bytes"
    # 【通用规则】print(settings.jwt_algorithm) -> 'HS256'（普通 str）；
    # 谁调用它：security.py 签发和验签时共用，防止算法篡改漏洞。
    jwt_algorithm: str = "HS256"
    # 【通用规则】print(settings.access_token_expire_minutes) -> 60（普通 int 分钟数）；
    # 谁调用它：security.py:create_access_token；删了无法算 Token 过期时间。
    access_token_expire_minutes: int = 60


# 【通用规则】模块级单例：启动时只读一次磁盘 .env 并缓存，避免每个请求重复读文件拖慢接口。
# 谁调用它：database.py、security.py、main.py、alembic/env.py 均从这里导入 settings。
# print(settings.model_dump()) ->
# {'app_name': 'Mini-Saleor API', 'debug': True,
#  'database_url': 'sqlite:///./mini_saleor.db', 'jwt_algorithm': 'HS256', ...}
settings = Settings()

# === 本文件 X 光速查表（变量 -> 内存真实长相 -> 通俗等价物）===
# model_config: {'env_file': '.env', 'extra': 'ignore', ...} -> 配置读取规则 dict
# settings.database_url: 'sqlite:///./mini_saleor.db' -> 普通 str
# settings: {'app_name': 'Mini-Saleor API', 'debug': True, ...} -> 只读全局配置 dict
