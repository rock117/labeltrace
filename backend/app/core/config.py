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
    # 服务端硬链接入库：白名单根目录；`;` / 换行分隔（跨平台统一，不用 `:`）。
    # 空则拒绝页面加载。可用环境变量 INGEST_ALLOW_ROOTS 覆盖。
    ingest_allow_roots: str = "C:/rock"
    # 训练 / 推测默认 Provider id（历史 ENV 名 *_EXECUTOR）；P0 仅 mock 可跑
    train_executor: str = "mock"
    infer_executor: str = "mock"
    # 标注台 AI 辅助（ONNX 或 Ultralytics .pt；与 ml_models 无关）
    assist_weights_dir: str = "./data/assist_weights"
    assist_detect_model_id: str = "yolov8n"
    # 绝对/相对路径覆盖检测权重（.pt / .onnx）；空则按 model_id 在 weights_dir 解析
    assist_detect_weight_path: str = ""
    assist_sam_model_id: str = "sam2_hiera_tiny"
    assist_ort_device: str = "cpu"  # cpu | cuda
    assist_detect_model_url: str = (
        "https://github.com/CVHub520/X-AnyLabeling/releases/download/v0.1.0/yolov8n.onnx"
    )
    assist_sam_encoder_url: str = (
        "https://github.com/CVHub520/X-AnyLabeling/releases/download/v2.5.0/"
        "sam2.1_hiera_tiny.encoder.onnx"
    )
    assist_sam_decoder_url: str = (
        "https://github.com/CVHub520/X-AnyLabeling/releases/download/v2.5.0/"
        "sam2.1_hiera_tiny.decoder.onnx"
    )
    # 逗号分隔的用户名。启动时只把已注册用户标为平台超管，不自动降权。
    platform_admins: str = ""


@lru_cache
def get_settings() -> Settings:
    return Settings()
