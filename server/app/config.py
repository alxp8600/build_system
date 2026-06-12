"""全局配置（环境变量驱动）"""
from functools import lru_cache
from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", env_prefix="PORTAL_", extra="ignore")

    # 基础
    app_name: str = "SDK Build Portal"
    env: str = "dev"
    debug: bool = False
    host: str = "0.0.0.0"
    port: int = 8080

    # 数据库
    db_url: str = "postgresql+asyncpg://portal:portal@localhost:5432/portal"

    # 存储
    storage_backend: str = "local"        # local | minio
    storage_root: str = "/data/sdk-builds"
    minio_endpoint: str = "minio:9000"
    minio_access_key: str = "minioadmin"
    minio_secret_key: str = "minioadmin"
    minio_bucket: str = "sdk-builds"
    minio_secure: bool = False

    # Redis（任务队列 / 缓存 / token）
    redis_url: str = "redis://localhost:6379/0"

    # 安全
    jwt_secret: str = Field(default="please-change-me", min_length=16)
    jwt_algorithm: str = "HS256"
    jwt_expire_minutes: int = 480

    # KMS / 密钥管理（这里为简化用本地文件，生产请接 Vault/KMS）
    master_key_file: str = "/run/secrets/master.key"

    # 上传限制
    upload_max_size: int = 500 * 1024 * 1024     # 单文件 500MB
    upload_chunk_size: int = 5 * 1024 * 1024     # 5MB
    upload_session_ttl: int = 3600

    # 保留策略配置
    retention_config_path: str = "/etc/portal/retention.yaml"

    # 通知
    dingtalk_webhook: str = ""

    # CORS
    cors_origins: list[str] = ["*"]


@lru_cache
def get_settings() -> Settings:
    return Settings()