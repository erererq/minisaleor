from pydantic_settings import BaseSettings,SettingsConfigDict

class Settings(BaseSettings):
    """全局应用配置。

    为什么使用 pydantic-settings 集中管理配置？
    1. 避免在代码里硬编码数据库密码、JWT 密钥等敏感信息，统一从 `.env` 或环境变量读取。
    2. 启动时自动做类型校验（比如端口必须是 int），如果缺少关键配置会立刻报错，不会跑到一半才崩。
    3. 本地开发、测试环境、生产环境只需切换 `.env` 文件即可，不需要改动业务代码。
    """

    model_config=SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore"
    )

    app_name:str ="Mini-Saleor API"
    debug: bool = True
    database_url:str = "sqlite:///./mini_saleor.db"
    secret_key:str = "dev-only-change-me-to-a-long-random-secret-key-at-least-32-bytes"
    jwt_algorithm:str="HS256"
    access_token_expire_minutes:int=60

settings=Settings()