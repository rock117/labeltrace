"""平台超管：生效配置视图（env + DB），密钥脱敏；服务器入库白名单可写库。"""

from __future__ import annotations

from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.api.admin import require_platform_admin
from app.auth.approval import registration_requires_approval
from app.auth.deps import CurrentUser
from app.core.config import get_settings
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.system_setting import SystemSetting
from app.services.ingest import (
    effective_ingest_allow_roots_raw,
    join_allow_roots,
    probe_allow_root,
    require_usable_allow_root,
    split_allow_roots_text,
)

logger = get_logger("labeltrace.api.admin_config")

router = APIRouter(prefix="/admin/config", tags=["admin-config"])

ConfigSection = Literal[
    "account",
    "ingest",
    "assist",
    "jobs",
    "storage",
]


class ConfigFieldOut(BaseModel):
    key: str
    label: str
    value: Any
    source: str = Field(description="database | environment | default")
    editable_here: bool = False
    secret: bool = False
    hint: str | None = None


class ConfigSectionOut(BaseModel):
    id: ConfigSection
    title: str
    description: str
    fields: list[ConfigFieldOut]


class AdminConfigOut(BaseModel):
    sections: list[ConfigSectionOut]


def _mask(value: str) -> str:
    text = (value or "").strip()
    if not text:
        return "（空）"
    if len(text) <= 4:
        return "****"
    return f"****{text[-4:]}"


def _split_admins(raw: str) -> list[str]:
    return [p.strip() for p in (raw or "").split(",") if p.strip()]


def _account_section(db: Session) -> ConfigSectionOut:
    s = get_settings()
    requires = registration_requires_approval(db)
    return ConfigSectionOut(
        id="account",
        title="账号策略",
        description="注册审核与鉴权相关生效值。注册审核仍在「用户管理」中修改。",
        fields=[
            ConfigFieldOut(
                key="registration_requires_approval",
                label="新注册需审核",
                value=requires,
                source="database",
                editable_here=False,
                hint="修改入口：用户管理顶部开关（PUT /v1/admin/settings）",
            ),
            ConfigFieldOut(
                key="platform_admins",
                label="平台超管用户名（启动提权名单）",
                value=_split_admins(s.platform_admins),
                source="environment",
                hint="PLATFORM_ADMINS；启动时仅提权已注册用户，不自动降权",
            ),
            ConfigFieldOut(
                key="auth_allow_dev_header",
                label="允许开发头 X-User-Id 自动建号",
                value=bool(s.auth_allow_dev_header),
                source="environment",
                hint="AUTH_ALLOW_DEV_HEADER；生产应关闭",
            ),
            ConfigFieldOut(
                key="jwt_expire_hours",
                label="JWT 有效期（小时）",
                value=s.jwt_expire_hours,
                source="environment",
            ),
            ConfigFieldOut(
                key="jwt_secret",
                label="JWT 密钥",
                value=_mask(s.jwt_secret),
                source="environment",
                secret=True,
                hint="仅展示脱敏；不可在此修改",
            ),
        ],
    )


def _settings_row(db: Session) -> SystemSetting:
    row = db.get(SystemSetting, 1)
    if row is None:
        raise NotFoundError("系统设置不存在")
    return row


class IngestRootStatusOut(BaseModel):
    path: str
    ok: bool
    exists: bool
    is_dir: bool
    readable: bool
    message: str


def _probe_items(roots: list[str]) -> list[IngestRootStatusOut]:
    return [IngestRootStatusOut(**probe_allow_root(p)) for p in roots]


def _ingest_section(db: Session) -> ConfigSectionOut:
    raw, source = effective_ingest_allow_roots_raw(db)
    roots = split_allow_roots_text(raw)
    items = _probe_items(roots)
    return ConfigSectionOut(
        id="ingest",
        title="服务器入库",
        description=(
            "控制素材库 / 数据集「从服务器目录加载」可访问的本机路径范围。"
            "仅白名单内的目录可被扫描并硬链接入库；源文件只读，不会被改写或删除。"
            "数据库有配置时优先于环境变量。"
        ),
        fields=[
            ConfigFieldOut(
                key="ingest_allow_roots",
                label="白名单根目录",
                value=[it.model_dump() for it in items],
                source=source,
                editable_here=True,
            ),
        ],
    )


class IngestAllowRootsIn(BaseModel):
    roots: list[str] = Field(default_factory=list)


class IngestAllowRootsOut(BaseModel):
    items: list[IngestRootStatusOut]
    roots: list[str]
    source: str


def _assist_section() -> ConfigSectionOut:
    s = get_settings()
    return ConfigSectionOut(
        id="assist",
        title="AI 辅助",
        description="标注台 AI 辅助的环境默认值；模型目录启用项优先于此处。",
        fields=[
            ConfigFieldOut(
                key="assist_weights_dir",
                label="权重目录",
                value=s.assist_weights_dir,
                source="environment",
            ),
            ConfigFieldOut(
                key="assist_detect_model_id",
                label="默认检测模型 id",
                value=s.assist_detect_model_id,
                source="environment",
            ),
            ConfigFieldOut(
                key="assist_detect_weight_path",
                label="检测权重路径覆盖",
                value=s.assist_detect_weight_path or "（空，按 model_id 解析）",
                source="environment",
            ),
            ConfigFieldOut(
                key="assist_sam_model_id",
                label="默认分割模型 id",
                value=s.assist_sam_model_id,
                source="environment",
            ),
            ConfigFieldOut(
                key="assist_ort_device",
                label="推理设备",
                value=s.assist_ort_device,
                source="environment",
                hint="cpu | cuda",
            ),
        ],
    )


def _jobs_section() -> ConfigSectionOut:
    s = get_settings()
    return ConfigSectionOut(
        id="jobs",
        title="任务与日志",
        description="后台任务队列与日志级别。",
        fields=[
            ConfigFieldOut(
                key="job_backend",
                label="任务后端",
                value=s.job_backend,
                source="environment",
            ),
            ConfigFieldOut(
                key="job_poll_interval_sec",
                label="轮询间隔（秒）",
                value=s.job_poll_interval_sec,
                source="environment",
            ),
            ConfigFieldOut(
                key="job_lease_sec",
                label="租约（秒）",
                value=s.job_lease_sec,
                source="environment",
            ),
            ConfigFieldOut(
                key="log_level",
                label="日志级别",
                value=s.log_level,
                source="environment",
            ),
            ConfigFieldOut(
                key="train_executor",
                label="训练执行器默认",
                value=s.train_executor,
                source="environment",
            ),
            ConfigFieldOut(
                key="infer_executor",
                label="推测执行器默认",
                value=s.infer_executor,
                source="environment",
            ),
        ],
    )


def _storage_section() -> ConfigSectionOut:
    s = get_settings()
    return ConfigSectionOut(
        id="storage",
        title="存储",
        description="二进制存储后端（部署级，只读展示；切后端需改环境变量并重启）。",
        fields=[
            ConfigFieldOut(
                key="blob_backend",
                label="存储后端",
                value=s.blob_backend,
                source="environment",
            ),
            ConfigFieldOut(
                key="blob_local_root",
                label="本地根目录",
                value=s.blob_local_root,
                source="environment",
            ),
            ConfigFieldOut(
                key="blob_s3_bucket",
                label="S3 Bucket",
                value=s.blob_s3_bucket,
                source="environment",
            ),
            ConfigFieldOut(
                key="blob_s3_endpoint",
                label="S3 Endpoint",
                value=s.blob_s3_endpoint or "（空）",
                source="environment",
            ),
            ConfigFieldOut(
                key="blob_s3_region",
                label="S3 Region",
                value=s.blob_s3_region,
                source="environment",
            ),
            ConfigFieldOut(
                key="blob_s3_access_key",
                label="S3 Access Key",
                value=_mask(s.blob_s3_access_key),
                source="environment",
                secret=True,
            ),
            ConfigFieldOut(
                key="blob_s3_secret_key",
                label="S3 Secret Key",
                value=_mask(s.blob_s3_secret_key),
                source="environment",
                secret=True,
            ),
        ],
    )


SECTION_BUILDERS = {
    "account": lambda db: _account_section(db),
    "ingest": lambda db: _ingest_section(db),
    "assist": lambda _db: _assist_section(),
    "jobs": lambda _db: _jobs_section(),
    "storage": lambda _db: _storage_section(),
}


@router.get("", response_model=AdminConfigOut)
def get_admin_config(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminConfigOut:
    sections = [
        SECTION_BUILDERS["account"](db),
        SECTION_BUILDERS["ingest"](db),
        SECTION_BUILDERS["assist"](db),
        SECTION_BUILDERS["jobs"](db),
        SECTION_BUILDERS["storage"](db),
    ]
    return AdminConfigOut(sections=sections)


@router.put("/ingest/allow-roots", response_model=IngestAllowRootsOut)
def put_ingest_allow_roots(
    body: IngestAllowRootsIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> IngestAllowRootsOut:
    cleaned = [p.strip() for p in body.roots if p and str(p).strip()]
    row = _settings_row(db)
    prev_raw, _ = effective_ingest_allow_roots_raw(db)
    prev = split_allow_roots_text(prev_raw)
    prev_lower = {p.lower() for p in prev}
    # 仅校验新增/改写路径；已有条目可保留（重启后可能失效，由状态列展示）
    final: list[str] = []
    seen: set[str] = set()
    for path in cleaned:
        key = path.lower()
        if key in seen:
            continue
        seen.add(key)
        if key in prev_lower:
            final.append(path)
        else:
            final.append(require_usable_allow_root(path))
    row.ingest_allow_roots = join_allow_roots(final)
    db.commit()
    items = _probe_items(final)
    logger.info(
        "ingest_allow_roots_saved actor=%s count=%s",
        actor.id,
        len(final),
    )
    return IngestAllowRootsOut(
        items=items,
        roots=[it.path for it in items],
        source="database",
    )


@router.get("/{section_id}", response_model=ConfigSectionOut)
def get_admin_config_section(
    section_id: ConfigSection,
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> ConfigSectionOut:
    return SECTION_BUILDERS[section_id](db)
