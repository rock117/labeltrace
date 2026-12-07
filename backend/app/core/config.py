"""应用配置。"""

from functools import lru_cache

from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_file=".env",
        env_file_encoding="utf-8",
        extra="ignore",
    )

    app_name: str = "LabelTrace API"
    database_url: str = (
        "postgresql+psycopg2://postgres:postgres@127.0.0.1:15432/labeltrace"
    )
    blob_backend: str = "local"
    blob_local_root: str = "./data/blobs"
    blob_s3_bucket: str = "labeltrace"
    blob_s3_endpoint: str = ""
    blob_s3_access_key: str = ""
    blob_s3_secret_key: str = ""
    blob_s3_region: str = "us-east-1"
    job_backend: str = "pg"
    job_poll_interval_sec: float = 0.5
    job_lease_sec: int = 300
    log_level: str = "INFO"
    jwt_secret: str = "labeltrace-dev-secret-change-me"
    jwt_expire_hours: int = 72
    # 测试/过渡：允许 X-User-Id 自动建号；生产应设为 false
    auth_allow_dev_header: bool = True
    # 服务端硬链接入库：白名单根目录；`;` / 换行分隔，Linux 也可用 `:`。
    # 空则拒绝页面加载。可用环境变量 INGEST_ALLOW_ROOTS 覆盖。
    ingest_allow_roots: str = "C:/rock"
    # 训练 / 推测执行器：mock | local | external（P0 仅 mock 可用）
    train_executor: str = "mock"
    infer_executor: str = "mock"
    # 逗号分隔的用户名。启动时只把已注册用户标为平台超管，不自动降权。
    platform_admins: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
