"""平台超管：AI 辅助模型目录 CRUD。路径在 /api/v1/admin 下。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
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
from app.db.soft_delete import mark_deleted
from app.models.assist_model import AssistModel
from app.models.ml_model import MlModel
from app.models.ml_model_file import MlModelFile
from app.models.project import Project
from app.services.assist_catalog import KINDS, clear_other_defaults
from app.storage.factory import get_blob_store
from pathlib import Path
import re

logger = get_logger("labeltrace.api.admin_assist_models")

router = APIRouter(prefix="/admin", tags=["admin"])

Kind = Literal["detect", "segment"]


class AssistModelIn(BaseModel):
    slug: str = Field(..., min_length=1, max_length=64)
    display_name: str = Field(..., alias="displayName", min_length=1, max_length=128)
    kind: Kind
    weight_path: str = Field(..., alias="weightPath", min_length=1)
    weight_url: str | None = Field(None, alias="weightUrl")
    description: str | None = None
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
    enabled: bool | None = None
    is_default: bool | None = Field(None, alias="isDefault")
    sort_order: int | None = Field(None, alias="sortOrder")

    model_config = {"populate_by_name": True}


class FromMlModelIn(BaseModel):
    ml_model_id: UUID = Field(..., alias="mlModelId")
    slug: str | None = Field(None, min_length=1, max_length=64)
    display_name: str | None = Field(None, alias="displayName")
    description: str | None = None
    kind: Kind = "detect"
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
    source: str
    storage_backend: str | None
    storage_key: str | None
    ml_model_id: UUID | None
    enabled: bool
    is_default: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


class AssistModelPage(BaseModel):
    items: list[AssistModelOut]
    total: int
    limit: int
    offset: int


DETECT_UPLOAD_SUFFIXES = frozenset({".pt", ".pth", ".onnx"})
MAX_UPLOAD_BYTES = 512 * 1024 * 1024
# 后台「模型列表」只展示手动添加项；path/ENV 兜底不进运维列表
MANUAL_SOURCES = frozenset({"upload", "ml_model"})


def _out(row: AssistModel) -> AssistModelOut:
    return AssistModelOut(
        id=row.id,
        slug=row.slug,
        display_name=row.display_name,
        kind=row.kind,
        weight_path=row.weight_path,
        weight_url=row.weight_url,
        description=row.description,
        source=row.source or "path",
        storage_backend=row.storage_backend,
        storage_key=row.storage_key,
        ml_model_id=row.ml_model_id,
        enabled=bool(row.enabled),
        is_default=bool(row.is_default),
        sort_order=int(row.sort_order),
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
    q = select(AssistModel).where(AssistModel.source.in_(MANUAL_SOURCES))
    count_q = (
        select(func.count())
        .select_from(AssistModel)
        .where(AssistModel.source.in_(MANUAL_SOURCES))
    )
    if kind is not None:
        if kind not in KINDS:
            raise ValidationAppError("kind 须为 detect 或 segment")
        q = q.where(AssistModel.kind == kind)
        count_q = count_q.where(AssistModel.kind == kind)
    total = db.scalar(count_q) or 0
    rows = db.scalars(
        q.order_by(
            AssistModel.kind.asc(),
            AssistModel.sort_order.asc(),
            AssistModel.created_at.asc(),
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
    row = AssistModel(
        id=uuid4(),
        slug=_validate_slug(body.slug),
        display_name=body.display_name.strip(),
        kind=body.kind,
        weight_path=body.weight_path.strip(),
        weight_url=(body.weight_url or "").strip() or None,
        description=(body.description or "").strip() or None,
        source="path",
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
    if "enabled" in data and data["enabled"] is not None:
        row.enabled = bool(data["enabled"])
        if not row.enabled and row.is_default:
            row.is_default = False
    if "sort_order" in data and data["sort_order"] is not None:
        row.sort_order = int(data["sort_order"])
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


@router.post("/assist-models/upload", response_model=AssistModelOut)
def upload_assist_model(
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    file: Annotated[UploadFile, File()],
    display_name: Annotated[str, Form(alias="displayName")],
    slug: Annotated[str | None, Form()] = None,
    description: Annotated[str | None, Form()] = None,
    kind: Annotated[Kind, Form()] = "detect",
    enabled: Annotated[bool, Form()] = True,
    is_default: Annotated[bool, Form(alias="isDefault")] = False,
    sort_order: Annotated[int, Form(alias="sortOrder")] = 0,
) -> AssistModelOut:
    if kind != "detect":
        raise ValidationAppError("P0 仅支持上传 detect 单文件权重")
    name = Path(file.filename or "weight.bin").name
    suffix = Path(name).suffix.lower()
    if suffix not in DETECT_UPLOAD_SUFFIXES:
        raise ValidationAppError("仅支持 .pt / .pth / .onnx")
    raw = file.file.read(MAX_UPLOAD_BYTES + 1)
    if len(raw) > MAX_UPLOAD_BYTES:
        raise ValidationAppError("权重文件过大（上限 512MB）")
    if not raw:
        raise ValidationAppError("空文件")
    disp = (display_name or name).strip()
    if not disp:
        raise ValidationAppError("名称不能为空")
    mid = uuid4()
    backend = get_settings().blob_backend
    key = f"assist_models/{mid}/{name}"
    store = get_blob_store(backend)
    store.put(key, raw, content_type="application/octet-stream")
    row = AssistModel(
        id=mid,
        slug=_validate_slug(slug) if slug and slug.strip() else _auto_slug(disp),
        display_name=disp,
        kind=kind,
        weight_path=name,
        description=(description or "").strip() or None,
        source="upload",
        storage_backend=backend,
        storage_key=key,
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
        "assist_model_uploaded id=%s bytes=%s actor=%s", mid, len(raw), actor.id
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
