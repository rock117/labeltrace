"""平台超管：AI 辅助模型目录 CRUD。路径在 /api/v1/admin 下。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.api.admin import require_platform_admin
from app.auth.deps import CurrentUser
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.db.soft_delete import mark_deleted
from app.models.assist_model import AssistModel
from app.services.assist_catalog import KINDS, clear_other_defaults

logger = get_logger("labeltrace.api.admin_assist_models")

router = APIRouter(prefix="/admin", tags=["admin"])

Kind = Literal["detect", "segment"]


class AssistModelIn(BaseModel):
    slug: str = Field(..., min_length=1, max_length=64)
    display_name: str = Field(..., alias="displayName", min_length=1, max_length=128)
    kind: Kind
    weight_path: str = Field(..., alias="weightPath", min_length=1)
    weight_url: str | None = Field(None, alias="weightUrl")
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
    enabled: bool | None = None
    is_default: bool | None = Field(None, alias="isDefault")
    sort_order: int | None = Field(None, alias="sortOrder")

    model_config = {"populate_by_name": True}


class AssistModelOut(BaseModel):
    id: UUID
    slug: str
    display_name: str
    kind: str
    weight_path: str
    weight_url: str | None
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


def _out(row: AssistModel) -> AssistModelOut:
    return AssistModelOut(
        id=row.id,
        slug=row.slug,
        display_name=row.display_name,
        kind=row.kind,
        weight_path=row.weight_path,
        weight_url=row.weight_url,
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


@router.get("/assist-models", response_model=AssistModelPage)
def list_admin_assist_models(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    kind: str | None = Query(None),
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AssistModelPage:
    q = select(AssistModel)
    count_q = select(func.count()).select_from(AssistModel)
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
