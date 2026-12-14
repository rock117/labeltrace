"""平台超管：AI 辅助模型目录 CRUD。路径在 /api/v1/admin 下。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

import io
import re
import zipfile
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.admin import require_platform_admin
from app.auth.deps import CurrentUser
from app.core.config import get_settings
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.db.soft_delete import INCLUDE_DELETED, mark_deleted
from app.models.assist_model import AssistModel
from app.models.ml_model import MlModel
from app.models.ml_model_file import MlModelFile
from app.models.project import Project
from app.jobs.service import JobService, get_job_service
from app.services.assets import content_disposition_attachment
from app.services.assist_catalog import CATALOG_SOURCES, KINDS, clear_other_defaults
from app.services.assist_presets import (
    catalog_model_downloadable,
    catalog_model_export_sources,
    direct_download_files,
    get_preset,
    list_presets_with_status,
)
from app.storage.factory import get_blob_store

logger = get_logger("labeltrace.api.admin_assist_models")

router = APIRouter(prefix="/admin", tags=["admin"])

Kind = Literal["detect", "segment"]


class AssistModelIn(BaseModel):
    slug: str | None = Field(None, min_length=1, max_length=64)
    display_name: str = Field(..., alias="displayName", min_length=1, max_length=128)
    kind: Kind
    weight_path: str = Field(..., alias="weightPath", min_length=1)
    weight_url: str | None = Field(None, alias="weightUrl")
    description: str | None = None
    xal_type: str | None = Field(None, alias="xalType", max_length=64)
    provider: str = Field("local", max_length=64)
    provider_options: dict | None = Field(None, alias="providerOptions")
    enabled: bool = True
    is_default: bool = Field(False, alias="isDefault")
    sort_order: int = Field(0, alias="sortOrder")

    model_config = {"populate_by_name": True}


class AssistModelPatch(BaseModel):
    slug: str | None = Field(None, min_length=1, max_length=64)
    display_name: str | None = Field(None, alias="displayName", min_length=1, max_length=128)
    kind: Kind | None = None
    weight_path: str | None = Field(None, alias="weightPath", min_length=1)
    weight_url: str | None = Field(None, alias="weightUrl")
    description: str | None = None
    xal_type: str | None = Field(None, alias="xalType", max_length=64)
    provider: str | None = Field(None, max_length=64)
    provider_options: dict | None = Field(None, alias="providerOptions")
    enabled: bool | None = None
    is_default: bool | None = Field(None, alias="isDefault")
    sort_order: int | None = Field(None, alias="sortOrder")

    model_config = {"populate_by_name": True}


class FromMlModelIn(BaseModel):
    ml_model_id: UUID = Field(..., alias="mlModelId")
    slug: str | None = Field(default=None, max_length=64)
    display_name: str | None = Field(None, alias="displayName")
    description: str | None = None
    kind: Kind = "detect"
    xal_type: str | None = Field(None, alias="xalType", max_length=64)
    enabled: bool = True
    is_default: bool = Field(False, alias="isDefault")
    sort_order: int = Field(0, alias="sortOrder")

    model_config = {"populate_by_name": True}


class MlPickOut(BaseModel):
    id: UUID
    name: str
    project_id: UUID
    project_name: str
    source: str
    status: str
    format: str
    weight_filename: str
    created_at: datetime


class MlPickPage(BaseModel):
    items: list[MlPickOut]
    total: int
    limit: int
    offset: int


class AssistModelOut(BaseModel):
    id: UUID
    slug: str
    display_name: str
    kind: str
    weight_path: str
    weight_url: str | None
    description: str | None
    xal_type: str | None = None
    provider: str = "local"
    provider_options: dict | None = None
    launch_command: str | None = Field(
        None, description="由 python_bin+adapter+model_path 拼出的推荐启动命令"
    )
    source: str
    storage_backend: str | None
    storage_key: str | None
    ml_model_id: UUID | None
    enabled: bool
    is_default: bool
    sort_order: int
    downloadable: bool = False
    created_at: datetime
    updated_at: datetime


class AssistModelPage(BaseModel):
    items: list[AssistModelOut]
    total: int
    limit: int
    offset: int


class PresetFileOut(BaseModel):
    filename: str
    url: str
    role: str | None = None


class AssistPresetOut(BaseModel):
    slug: str
    display_name: str
    kind: str
    provider: str
    xal_type: str | None = None
    runnable: bool
    description: str
    files: list[PresetFileOut]
    installed: bool
    enabled: bool
    assist_model_id: str | None
    files_ready: bool


class AssistPresetListOut(BaseModel):
    items: list[AssistPresetOut]


class PresetJobOut(BaseModel):
    job_id: str
    status: str
    slug: str
    mode: str
    display_name: str


DETECT_UPLOAD_SUFFIXES = frozenset({".pt", ".pth", ".onnx"})
MAX_UPLOAD_BYTES = 512 * 1024 * 1024


def _out(row: AssistModel) -> AssistModelOut:
    from app.assist.external_runner import build_launch_command

    opts = row.provider_options if isinstance(row.provider_options, dict) else None
    return AssistModelOut(
        id=row.id,
        slug=row.slug,
        display_name=row.display_name,
        kind=row.kind,
        weight_path=row.weight_path,
        weight_url=row.weight_url,
        description=row.description,
        xal_type=row.xal_type,
        provider=(row.provider or "local"),
        provider_options=opts,
        launch_command=build_launch_command(opts),
        source=row.source or "path",
        storage_backend=row.storage_backend,
        storage_key=row.storage_key,
        ml_model_id=row.ml_model_id,
        enabled=bool(row.enabled),
        is_default=bool(row.is_default),
        sort_order=int(row.sort_order),
        downloadable=catalog_model_downloadable(row),
        created_at=row.created_at,
        updated_at=row.updated_at,
    )


def _validate_slug(slug: str) -> str:
    s = slug.strip()
    if not s:
        raise ValidationAppError("slug 不能为空")
    return s


def _auto_slug(display_name: str) -> str:
    base = re.sub(r"[^a-zA-Z0-9_-]+", "-", display_name.strip().lower()).strip("-")
    if not base:
        base = "model"
    return f"{base[:40]}-{uuid4().hex[:8]}"


def _weight_file_for(db: Session, model_id: UUID) -> MlModelFile | None:
    files = list(
        db.scalars(select(MlModelFile).where(MlModelFile.model_id == model_id)).all()
    )
    for f in files:
        ext = Path(f.storage_key or f.filename or "").suffix.lower()
        if ext in DETECT_UPLOAD_SUFFIXES:
            return f
    return None


@router.get("/assist-models", response_model=AssistModelPage)
def list_admin_assist_models(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    kind: str | None = Query(None),
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AssistModelPage:
    q = select(AssistModel).where(AssistModel.source.in_(CATALOG_SOURCES))
    count_q = (
        select(func.count())
        .select_from(AssistModel)
        .where(AssistModel.source.in_(CATALOG_SOURCES))
    )
    if kind is not None:
        if kind not in KINDS:
            raise ValidationAppError("kind 须为 detect 或 segment")
        q = q.where(AssistModel.kind == kind)
        count_q = count_q.where(AssistModel.kind == kind)
    total = db.scalar(count_q) or 0
    rows = db.scalars(
        q.order_by(
            AssistModel.created_at.desc(),
            AssistModel.id.desc(),
        )
        .limit(limit)
        .offset(offset)
    ).all()
    return AssistModelPage(
        items=[_out(r) for r in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.post("/assist-models", response_model=AssistModelOut)
def create_assist_model(
    body: AssistModelIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistModelOut:
    if body.kind not in KINDS:
        raise ValidationAppError("kind 须为 detect 或 segment")
    from app.assist.xal_types import (
        normalize_detect_xal_type,
        normalize_segment_xal_type,
    )

    disp = body.display_name.strip()
    xt = (
        normalize_segment_xal_type(body.xal_type)
        if body.kind == "segment"
        else normalize_detect_xal_type(body.xal_type)
    )
    provider = (body.provider or "local").strip() or "local"
    if provider in ("http", "external"):
        raise ValidationAppError("勿使用 http / external 作为 Provider id")
    # 本接口登记远程 HTTP / 外部 Runner；本机权重走 upload / from-ml-model / preset
    if provider == "local":
        raise ValidationAppError(
            "本机权重请用「上传 / 从模型库引入 / 官方预设」；"
            "本接口仅用于登记远程 HTTP 或外部 Runner（provider≠local）"
        )
    from app.assist.external_runner import (
        normalize_external_options,
        resolve_http_catalog_source,
        validate_runner_paths,
    )

    opts = normalize_external_options(
        body.provider_options
        if isinstance(body.provider_options, dict)
        else None
    ) or None
    source = resolve_http_catalog_source(opts)
    if source == "external_runner":
        # 本机路径必须存在，否则禁止入库；base_url 由 normalize 写 127.0.0.1
        validate_runner_paths(opts)
    else:
        base = str((opts or {}).get("base_url") or "").strip()
        if not base:
            raise ValidationAppError(
                "远程 HTTP 须在 providerOptions 中填写 base_url"
            )
    row = AssistModel(
        id=uuid4(),
        slug=_validate_slug(body.slug)
        if body.slug and body.slug.strip()
        else _auto_slug(disp),
        display_name=disp,
        kind=body.kind,
        weight_path=body.weight_path.strip(),
        weight_url=(body.weight_url or "").strip() or None,
        description=(body.description or "").strip() or None,
        source=source,
        xal_type=xt,
        provider=provider,
        provider_options=opts,
        enabled=body.enabled,
        is_default=body.is_default,
        sort_order=body.sort_order,
    )
    if row.is_default:
        clear_other_defaults(db, row.kind, None)
    db.add(row)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        logger.warning("assist_model_create_conflict actor=%s", actor.id)
        raise ConflictError("slug 已存在或默认项冲突") from e
    db.refresh(row)
    logger.info(
        "assist_model_created id=%s kind=%s slug=%s actor=%s",
        row.id,
        row.kind,
        row.slug,
        actor.id,
    )
    return _out(row)


@router.patch("/assist-models/{model_id}", response_model=AssistModelOut)
def patch_assist_model(
    model_id: UUID,
    body: AssistModelPatch,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistModelOut:
    row = db.get(AssistModel, model_id)
    if row is None:
        raise NotFoundError("辅助模型不存在")
    data = body.model_dump(exclude_unset=True)
    if "slug" in data and data["slug"] is not None:
        row.slug = _validate_slug(data["slug"])
    if "display_name" in data and data["display_name"] is not None:
        row.display_name = str(data["display_name"]).strip()
    if "kind" in data and data["kind"] is not None:
        if data["kind"] not in KINDS:
            raise ValidationAppError("kind 须为 detect 或 segment")
        row.kind = data["kind"]
    if "weight_path" in data and data["weight_path"] is not None:
        row.weight_path = str(data["weight_path"]).strip()
    if "weight_url" in data:
        wu = data["weight_url"]
        row.weight_url = (str(wu).strip() if wu else None) or None
    if "description" in data:
        desc = data["description"]
        row.description = (str(desc).strip() if desc else None) or None
    if "xal_type" in data:
        from app.assist.xal_types import (
            normalize_detect_xal_type,
            normalize_segment_xal_type,
        )

        raw_xt = data["xal_type"]
        if raw_xt is None or str(raw_xt).strip() == "":
            row.xal_type = None
        elif row.kind == "segment" or data.get("kind") == "segment":
            row.xal_type = normalize_segment_xal_type(str(raw_xt))
        else:
            row.xal_type = normalize_detect_xal_type(str(raw_xt))
    if "enabled" in data and data["enabled"] is not None:
        row.enabled = bool(data["enabled"])
        if not row.enabled and row.is_default:
            row.is_default = False
    if "sort_order" in data and data["sort_order"] is not None:
        row.sort_order = int(data["sort_order"])
    if "provider" in data and data["provider"] is not None:
        new_provider = str(data["provider"]).strip() or "local"
        if new_provider in ("http", "external"):
            raise ValidationAppError("勿使用 http / external 作为 Provider id")
        row.provider = new_provider
        # source：upload|ml_model|preset|remote|external_runner（无 path）
        if new_provider != "local":
            from app.assist.external_runner import resolve_http_catalog_source

            row.source = resolve_http_catalog_source(row.provider_options)
        elif (row.source or "") in ("remote", "external_runner"):
            # HTTP/Runner 改本机：有 Blob/项目引用则归 upload/ml_model，否则拒绝
            if row.ml_model_id is not None:
                row.source = "ml_model"
            elif row.storage_key:
                row.source = "upload"
            else:
                raise ValidationAppError(
                    "远程 / 外部 Runner 项无本机权重，不能改回本地；"
                    "请新建「上传 / 模型库 / 预设」条目"
                )
    if "provider_options" in data:
        from app.assist.external_runner import (
            normalize_external_options,
            resolve_http_catalog_source,
        )

        po = data["provider_options"]
        row.provider_options = (
            normalize_external_options(po) if isinstance(po, dict) else None
        ) or None
        if (row.provider or "local") != "local":
            from app.assist.external_runner import validate_runner_paths

            opts = row.provider_options if isinstance(row.provider_options, dict) else {}
            row.source = resolve_http_catalog_source(opts)
            if row.source == "external_runner":
                validate_runner_paths(opts)
            elif not str(opts.get("base_url") or "").strip():
                raise ValidationAppError(
                    "远程 HTTP 须在 providerOptions 中填写 base_url"
                )
    if "is_default" in data and data["is_default"] is not None:
        want = bool(data["is_default"])
        if want:
            if not row.enabled:
                raise ValidationAppError("未启用的模型不能设为默认")
            clear_other_defaults(db, row.kind, row.id)
            row.is_default = True
        else:
            row.is_default = False
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        logger.warning("assist_model_patch_conflict id=%s", model_id)
        raise ConflictError("slug 已存在或默认项冲突") from e
    db.refresh(row)
    logger.info(
        "assist_model_updated id=%s actor=%s", model_id, actor.id
    )
    return _out(row)


@router.delete("/assist-models/{model_id}")
def delete_assist_model(
    model_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, bool]:
    row = db.get(AssistModel, model_id)
    if row is None:
        raise NotFoundError("辅助模型不存在")
    mark_deleted(row, actor.id)
    row.is_default = False
    db.commit()
    logger.info("assist_model_deleted id=%s actor=%s", model_id, actor.id)
    return {"ok": True}


@router.get("/assist-models/presets", response_model=AssistPresetListOut)
def list_assist_presets(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistPresetListOut:
    """X-AnyLabeling 同源官方目录（固定有界，按 provider 分组由前端展示）。"""
    raw = list_presets_with_status(db)
    return AssistPresetListOut(
        items=[
            AssistPresetOut(
                slug=i["slug"],
                display_name=i["display_name"],
                kind=i["kind"],
                provider=i["provider"],
                xal_type=i["xal_type"],
                runnable=i["runnable"],
                description=i["description"],
                files=[PresetFileOut(**f) for f in i["files"]],
                installed=i["installed"],
                enabled=i["enabled"],
                assist_model_id=i["assist_model_id"],
                files_ready=i["files_ready"],
            )
            for i in raw
        ]
    )


def _enqueue_preset_job(
    *,
    db: Session,
    jobs: JobService,
    actor: CurrentUser,
    slug: str,
    mode: str,
) -> PresetJobOut:
    preset = get_preset(slug)
    if preset is None:
        raise NotFoundError("预设模型不存在")
    if mode == "install":
        if not preset.runnable:
            raise ValidationAppError(
                "该模型推理尚未接入，请用「下载权重」或复制地址；接入后可一键启用"
            )
        existing = db.scalar(
            select(AssistModel)
            .where(AssistModel.slug == preset.slug)
            .execution_options(**INCLUDE_DELETED)
        )
        if existing is not None and int(existing.is_deleted or 0) == 0:
            raise ConflictError("该预设已安装，可在列表中启用或设为默认")
        # 软删同 slug：允许入队，handler 内恢复登记
    direct = direct_download_files(preset)
    if not direct:
        raise ValidationAppError(
            "该模型无权重直链，无法后台下载；请复制地址后手动拉取"
        )
    job = jobs.enqueue(
        db,
        "assist_preset_install",
        {
            "mode": mode,
            "slug": preset.slug,
            "actor_id": actor.id,
            "display_name": preset.display_name,
            "download_urls": [
                {"filename": f.filename, "url": f.url} for f in direct
            ],
        },
        project_id=None,
        created_by=actor.id,
    )
    logger.info(
        "assist_preset_job_enqueued mode=%s slug=%s job_id=%s actor=%s",
        mode,
        preset.slug,
        job.id,
        actor.id,
    )
    return PresetJobOut(
        job_id=str(job.id),
        status=job.status,
        slug=preset.slug,
        mode=mode,
        display_name=preset.display_name,
    )


@router.get("/assist-models/{model_id}/export")
def export_catalog_assist_model(
    model_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """从本应用存储导出权重到浏览器（Blob 或本地缓存）；多文件打 zip。"""
    row = db.get(AssistModel, model_id)
    if row is None:
        raise NotFoundError("辅助模型不存在")
    if (row.source or "") not in CATALOG_SOURCES:
        raise ValidationAppError("仅目录内模型可导出")
    sources = catalog_model_export_sources(row)
    if not sources:
        raise ValidationAppError(
            "服务器上尚无该模型权重文件（上传/Blob 或本地缓存缺失）；"
            "可在「添加模型 → 官方目录」入队下载后再导出"
        )
    # 读完元数据即归还连接，再读盘
    slug = row.slug
    display = row.display_name
    sources_copy = list(sources)
    db.close()

    # 单文件：直接流式；多文件：zip
    if len(sources_copy) == 1:
        fname, local, backend, key = sources_copy[0]
        if local is not None and local.is_file():
            logger.info(
                "assist_model_export_local id=%s file=%s actor=%s",
                model_id,
                fname,
                actor.id,
            )
            return FileResponse(
                path=str(local),
                media_type="application/octet-stream",
                filename=fname,
                headers={
                    "Content-Disposition": content_disposition_attachment(fname),
                },
            )
        if backend and key:
            store = get_blob_store(backend)
            if not store.exists(key):
                raise NotFoundError("权重文件在存储中不存在")
            local_path = store.try_local_path(key)
            if local_path is not None and Path(local_path).is_file():
                return FileResponse(
                    path=str(local_path),
                    media_type="application/octet-stream",
                    filename=fname,
                    headers={
                        "Content-Disposition": content_disposition_attachment(
                            fname
                        ),
                    },
                )
            body = b"".join(store.get(key))
            logger.info(
                "assist_model_export_blob id=%s file=%s bytes=%s actor=%s",
                model_id,
                fname,
                len(body),
                actor.id,
            )
            return Response(
                content=body,
                media_type="application/octet-stream",
                headers={
                    "Content-Disposition": content_disposition_attachment(fname),
                },
            )
        raise NotFoundError("权重文件不可读")

    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", compression=zipfile.ZIP_STORED) as zf:
        for fname, local, backend, key in sources_copy:
            if local is not None and local.is_file():
                zf.write(local, arcname=fname)
                continue
            if backend and key:
                store = get_blob_store(backend)
                if not store.exists(key):
                    raise NotFoundError(f"权重文件不存在：{fname}")
                zf.writestr(fname, b"".join(store.get(key)))
                continue
            raise NotFoundError(f"权重文件不可读：{fname}")
    data = buf.getvalue()
    zip_name = f"{slug or 'assist-model'}.zip"
    logger.info(
        "assist_model_export_zip id=%s name=%s files=%s bytes=%s actor=%s",
        model_id,
        display,
        len(sources_copy),
        len(data),
        actor.id,
    )
    return Response(
        content=data,
        media_type="application/zip",
        headers={
            "Content-Disposition": content_disposition_attachment(zip_name),
        },
    )


@router.post(
    "/assist-models/presets/{slug}/download",
    response_model=PresetJobOut,
)
def download_assist_preset_weights(
    slug: str,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> PresetJobOut:
    """入队后台任务：仅下载权重到 ASSIST_WEIGHTS_DIR（不登记目录）。"""
    return _enqueue_preset_job(
        db=db, jobs=jobs, actor=actor, slug=slug, mode="download"
    )


@router.post(
    "/assist-models/presets/{slug}/install",
    response_model=PresetJobOut,
)
def install_assist_preset(
    slug: str,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> PresetJobOut:
    """入队后台任务：下载官方权重并登记为启用目录项；仅 runnable 预设。"""
    return _enqueue_preset_job(
        db=db, jobs=jobs, actor=actor, slug=slug, mode="install"
    )


@router.get("/ml-models-pickable", response_model=MlPickPage)
def list_ml_models_pickable(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    q: str = Query("", max_length=128),
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> MlPickPage:
    """超管添加辅助模型时：可选的项目训练/导入产物（ready 且含权重）。"""
    stmt = (
        select(MlModel, Project.name)
        .join(Project, Project.id == MlModel.project_id)
        .where(MlModel.status == "ready")
        .order_by(MlModel.created_at.desc())
    )
    key = q.strip()
    if key:
        stmt = stmt.where(MlModel.name.ilike(f"%{key}%"))
    rows = list(db.execute(stmt).all())
    pickable: list[tuple[MlModel, str, MlModelFile]] = []
    for ml, pname in rows:
        wf = _weight_file_for(db, ml.id)
        if wf is None:
            continue
        pickable.append((ml, str(pname), wf))
    total = len(pickable)
    page = pickable[offset : offset + limit]
    return MlPickPage(
        items=[
            MlPickOut(
                id=ml.id,
                name=ml.name,
                project_id=ml.project_id,
                project_name=pname,
                source=ml.source,
                status=ml.status,
                format=ml.format,
                weight_filename=Path(wf.filename or wf.storage_key).name,
                created_at=ml.created_at,
            )
            for ml, pname, wf in page
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


def _read_upload(file: UploadFile, *, label: str) -> tuple[str, bytes]:
    name = Path(file.filename or "weight.bin").name
    raw = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValidationAppError(f"{label}过大（上限 512MB）")
    if not raw:
        raise ValidationAppError(f"{label}为空")
    return name, raw


@router.post("/assist-models/upload", response_model=AssistModelOut)
def upload_assist_model(
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    display_name: str = Form(alias="displayName"),
    slug: str | None = Form(None),
    description: str | None = Form(None),
    kind: Kind = Form("detect"),
    enabled: bool = Form(True),
    is_default: bool = Form(False, alias="isDefault"),
    sort_order: int = Form(0, alias="sortOrder"),
    xal_type: str | None = Form(None, alias="xalType"),
    # detect：单文件；segment：encoder + decoder 双 ONNX
    file: UploadFile | None = File(None),
    encoder: UploadFile | None = File(None),
    decoder: UploadFile | None = File(None),
) -> AssistModelOut:
    disp = (display_name or "").strip()
    mid = uuid4()
    backend = get_settings().blob_backend
    store = get_blob_store(backend)

    from app.assist.xal_types import (
        normalize_detect_xal_type,
        normalize_segment_xal_type,
    )

    if kind == "detect":
        upload_xal_type = normalize_detect_xal_type(xal_type)
        if file is None:
            raise ValidationAppError("检测模型请上传权重文件（file）")
        name, raw = _read_upload(file, label="权重文件")
        suffix = Path(name).suffix.lower()
        if suffix not in DETECT_UPLOAD_SUFFIXES:
            raise ValidationAppError("检测权重仅支持 .pt / .pth / .onnx")
        if not disp:
            disp = Path(name).stem or name
        key = f"assist_models/{mid}/{name}"
        store.put(key, raw, content_type="application/octet-stream")
        weight_path = name
        storage_key = key
        nbytes = len(raw)
    elif kind == "segment":
        upload_xal_type = normalize_segment_xal_type(xal_type)
        if encoder is None or decoder is None:
            raise ValidationAppError("分割模型须同时上传 encoder 与 decoder（.onnx）")
        enc_name, enc_raw = _read_upload(encoder, label="encoder")
        dec_name, dec_raw = _read_upload(decoder, label="decoder")
        if Path(enc_name).suffix.lower() != ".onnx":
            raise ValidationAppError("encoder 须为 .onnx")
        if Path(dec_name).suffix.lower() != ".onnx":
            raise ValidationAppError("decoder 须为 .onnx")
        if not disp:
            # 优先从 encoder 文件名抽 stem：xxx.encoder.onnx → xxx
            stem = enc_name
            if stem.endswith(".encoder.onnx"):
                stem = stem[: -len(".encoder.onnx")]
            else:
                stem = Path(enc_name).stem
            disp = stem or "sam"
        stem_safe = re.sub(r"[^a-zA-Z0-9_-]+", "-", disp.strip().lower()).strip("-") or "sam"
        enc_key = f"assist_models/{mid}/{stem_safe}.encoder.onnx"
        dec_key = f"assist_models/{mid}/{stem_safe}.decoder.onnx"
        store.put(enc_key, enc_raw, content_type="application/octet-stream")
        store.put(dec_key, dec_raw, content_type="application/octet-stream")
        weight_path = f"{stem_safe}.encoder.onnx"
        storage_key = enc_key
        nbytes = len(enc_raw) + len(dec_raw)
    else:
        raise ValidationAppError("kind 须为 detect 或 segment")

    row = AssistModel(
        id=mid,
        slug=_validate_slug(slug) if slug and slug.strip() else _auto_slug(disp),
        display_name=disp,
        kind=kind,
        weight_path=weight_path,
        description=(description or "").strip() or None,
        source="upload",
        storage_backend=backend,
        storage_key=storage_key,
        xal_type=upload_xal_type,
        enabled=enabled,
        is_default=is_default,
        sort_order=sort_order,
    )
    if row.is_default:
        clear_other_defaults(db, row.kind, None)
    db.add(row)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        logger.warning("assist_model_upload_conflict actor=%s", actor.id)
        raise ConflictError("slug 已存在或默认项冲突") from e
    db.refresh(row)
    logger.info(
        "assist_model_uploaded id=%s kind=%s bytes=%s actor=%s",
        mid,
        kind,
        nbytes,
        actor.id,
    )
    return _out(row)


@router.post("/assist-models/from-ml-model", response_model=AssistModelOut)
def create_from_ml_model(
    body: FromMlModelIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AssistModelOut:
    if body.kind != "detect":
        raise ValidationAppError("P0 仅支持从项目模型引入 detect")
    ml = db.get(MlModel, body.ml_model_id)
    if ml is None:
        raise NotFoundError("项目模型不存在")
    if ml.status != "ready":
        raise ValidationAppError("项目模型不可用（非 ready）")
    pick = _weight_file_for(db, ml.id)
    if pick is None:
        raise ValidationAppError("项目模型没有可用的 .pt/.onnx 权重文件")
    from app.assist.xal_types import normalize_detect_xal_type

    mid = uuid4()
    fname = Path(pick.filename or pick.storage_key).name
    disp = (body.display_name or ml.name).strip()
    row = AssistModel(
        id=mid,
        slug=_validate_slug(body.slug)
        if body.slug and body.slug.strip()
        else _auto_slug(disp),
        display_name=disp,
        kind=body.kind,
        weight_path=fname,
        description=(body.description or ml.desc or "").strip() or None,
        source="ml_model",
        storage_backend=pick.storage_backend,
        storage_key=pick.storage_key,
        ml_model_id=ml.id,
        xal_type=normalize_detect_xal_type(body.xal_type),
        enabled=body.enabled,
        is_default=body.is_default,
        sort_order=body.sort_order,
    )
    if row.is_default:
        clear_other_defaults(db, row.kind, None)
    db.add(row)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError("slug 已存在或默认项冲突") from e
    db.refresh(row)
    logger.info(
        "assist_model_from_ml id=%s ml_model_id=%s actor=%s",
        mid,
        ml.id,
        actor.id,
    )
    return _out(row)
