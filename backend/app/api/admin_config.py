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
from app.core.errors import NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.system_setting import SystemSetting
from app.assist.detector import reset_assist_detector_cache
from app.assist.segmentor import reset_assist_segmentor_cache
from app.services.assist_settings import (
    ASSIST_CONFIG_KEYS,
    assist_field_sources,
    dump_assist_overrides,
    effective_assist_config,
    env_assist_config,
    load_assist_overrides,
    normalize_assist_override_value,
)
from app.services.ingest import (
    effective_ingest_allow_roots_raw,
    join_allow_roots,
    probe_allow_root,
    require_usable_allow_root,
    split_allow_roots_text,
)
from app.services.job_concurrency import (
    DEFAULT_MAX_RUNNING,
    JOBS_CONFIG_KEYS,
    dump_jobs_overrides,
    effective_jobs_config,
    jobs_field_sources,
    load_jobs_overrides,
    normalize_jobs_override_value,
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


_ASSIST_FIELD_META: list[tuple[str, str, str | None]] = [
    (
        "assist_weights_dir",
        "权重目录",
        "目录项相对路径与预设下载落盘根；推理选型走「模型管理」，此处不是冷启动兜底",
    ),
    (
        "assist_detect_model_id",
        "默认检测模型 id（运维）",
        "仅供预设下载/运维脚本；标注台不再用此 ENV 当推理兜底",
    ),
    (
        "assist_detect_weight_path",
        "检测权重路径覆盖（运维）",
        "运维用；空则按 model_id 在权重目录解析",
    ),
    (
        "assist_sam_model_id",
        "默认分割模型 id（运维）",
        "仅供预设下载/运维脚本；标注台不再用此 ENV 当推理兜底",
    ),
    ("assist_ort_device", "推理设备", "cpu 或 cuda"),
    ("assist_detect_model_url", "检测权重下载 URL", "本地缺失时可下载"),
    ("assist_sam_encoder_url", "分割 encoder 下载 URL", None),
    ("assist_sam_decoder_url", "分割 decoder 下载 URL", None),
]


def _assist_section(db: Session) -> ConfigSectionOut:
    cfg = effective_assist_config(db)
    sources = assist_field_sources(db)
    fields = [
        ConfigFieldOut(
            key=key,
            label=label,
            value=cfg.get(key, ""),
            source=sources.get(key, "environment"),
            editable_here=True,
            hint=hint,
        )
        for key, label, hint in _ASSIST_FIELD_META
    ]
    return ConfigSectionOut(
        id="assist",
        title="AI 辅助",
        description=(
            "推理设备、权重目录与下载 URL 等运维参数；"
            "库内覆盖优先于 ASSIST_* 环境变量。"
            "标注台推理只认「模型管理」已启用目录项——目录为空会明确报错，不再用此处默认 id 冷启动兜底。"
        ),
        fields=fields,
    )


class AssistConfigIn(BaseModel):
    """可只传要改的键；未传键保持库内原覆盖不变。"""

    values: dict[str, str] = Field(default_factory=dict)


class AssistFieldIn(BaseModel):
    value: str = ""


class AssistConfigOut(BaseModel):
    values: dict[str, str]
    sources: dict[str, str]


_JOBS_CONCURRENCY_META: list[tuple[str, str, str]] = [
    (
        "assist_batch_max_running",
        "批量自动标注同时运行上限",
        f"assist_batch；默认 {DEFAULT_MAX_RUNNING}；达上限后新任务保持排队（pending）",
    ),
    (
        "model_train_max_running",
        "模型训练同时运行上限",
        f"model_train；默认 {DEFAULT_MAX_RUNNING}；达上限后新任务保持排队（pending）",
    ),
]


def _jobs_section(db: Session) -> ConfigSectionOut:
    s = get_settings()
    cfg = effective_jobs_config(db)
    sources = jobs_field_sources(db)
    concurrency_fields = [
        ConfigFieldOut(
            key=key,
            label=label,
            value=cfg.get(key, DEFAULT_MAX_RUNNING),
            source=sources.get(key, "default"),
            editable_here=True,
            hint=hint,
        )
        for key, label, hint in _JOBS_CONCURRENCY_META
    ]
    return ConfigSectionOut(
        id="jobs",
        title="任务与日志",
        description=(
            "后台任务队列与日志级别。"
            "批量自动标注 / 训练可分别限制同时 running 数；超出的任务保持 pending（排队），"
            "有空位后再开始，不新增状态。"
        ),
        fields=[
            *concurrency_fields,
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
    "assist": lambda db: _assist_section(db),
    "jobs": lambda db: _jobs_section(db),
    "storage": lambda _db: _storage_section(),
}


class JobsConfigOut(BaseModel):
    values: dict[str, int]
    sources: dict[str, str]


class JobsFieldIn(BaseModel):
    value: str = ""


def _jobs_config_response(db: Session) -> JobsConfigOut:
    return JobsConfigOut(
        values=effective_jobs_config(db),
        sources=jobs_field_sources(db),
    )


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


def _assist_config_response(db: Session) -> AssistConfigOut:
    return AssistConfigOut(
        values=effective_assist_config(db),
        sources=assist_field_sources(db),
    )


@router.put("/assist", response_model=AssistConfigOut)
def put_assist_config(
    body: AssistConfigIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistConfigOut:
    """按键合并写入库内覆盖（只改提交的键）。"""
    overrides = dict(load_assist_overrides(db) or {})
    for k, v in body.values.items():
        if k not in ASSIST_CONFIG_KEYS:
            raise ValidationAppError(f"未知配置项：{k}")
        overrides[k] = normalize_assist_override_value(k, v)
    row = _settings_row(db)
    row.assist_config = dump_assist_overrides(overrides) if overrides else None
    db.commit()
    reset_assist_detector_cache()
    reset_assist_segmentor_cache()
    logger.info(
        "assist_config_saved actor=%s keys=%s",
        actor.id,
        list(body.values.keys()),
    )
    return _assist_config_response(db)


@router.put("/assist/{key}", response_model=AssistConfigOut)
def put_assist_config_field(
    key: str,
    body: AssistFieldIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistConfigOut:
    if key not in ASSIST_CONFIG_KEYS:
        raise ValidationAppError(f"未知配置项：{key}")
    overrides = dict(load_assist_overrides(db) or {})
    overrides[key] = normalize_assist_override_value(key, body.value)
    row = _settings_row(db)
    row.assist_config = dump_assist_overrides(overrides)
    db.commit()
    reset_assist_detector_cache()
    reset_assist_segmentor_cache()
    logger.info("assist_config_field_saved actor=%s key=%s", actor.id, key)
    return _assist_config_response(db)


@router.delete("/assist/{key}", response_model=AssistConfigOut)
def delete_assist_config_field(
    key: str,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistConfigOut:
    """删除单键库内覆盖，该键回退环境变量。"""
    if key not in ASSIST_CONFIG_KEYS:
        raise ValidationAppError(f"未知配置项：{key}")
    overrides = dict(load_assist_overrides(db) or {})
    if key not in overrides:
        return _assist_config_response(db)
    overrides.pop(key, None)
    row = _settings_row(db)
    row.assist_config = dump_assist_overrides(overrides) if overrides else None
    db.commit()
    reset_assist_detector_cache()
    reset_assist_segmentor_cache()
    logger.info("assist_config_field_cleared actor=%s key=%s", actor.id, key)
    return _assist_config_response(db)


@router.put("/jobs/{key}", response_model=JobsConfigOut)
def put_jobs_config_field(
    key: str,
    body: JobsFieldIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> JobsConfigOut:
    if key not in JOBS_CONFIG_KEYS:
        raise ValidationAppError(f"未知配置项：{key}")
    try:
        n = normalize_jobs_override_value(key, body.value)
    except ValueError as e:
        raise ValidationAppError(str(e)) from e
    overrides = dict(load_jobs_overrides(db) or {})
    overrides[key] = n
    row = _settings_row(db)
    row.jobs_config = dump_jobs_overrides(overrides)
    db.commit()
    logger.info("jobs_config_field_saved actor=%s key=%s value=%s", actor.id, key, n)
    return _jobs_config_response(db)


@router.delete("/jobs/{key}", response_model=JobsConfigOut)
def delete_jobs_config_field(
    key: str,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> JobsConfigOut:
    """删除单键库内覆盖，回退默认并发上限。"""
    if key not in JOBS_CONFIG_KEYS:
        raise ValidationAppError(f"未知配置项：{key}")
    overrides = dict(load_jobs_overrides(db) or {})
    if key not in overrides:
        return _jobs_config_response(db)
    overrides.pop(key, None)
    row = _settings_row(db)
    row.jobs_config = dump_jobs_overrides(overrides) if overrides else None
    db.commit()
    logger.info("jobs_config_field_cleared actor=%s key=%s", actor.id, key)
    return _jobs_config_response(db)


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
