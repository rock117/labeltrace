"""平台超管：全站素材检索与生命周期。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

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
from app.db.soft_delete import INCLUDE_DELETED, mark_deleted, restore_deleted
from app.models.asset import Asset
from app.models.library import Library
from app.services.entity_labels import project_names
from app.services.libraries import _blob_targets_for_asset, delete_blobs_best_effort

logger = get_logger("labeltrace.api.admin_assets")

router = APIRouter(prefix="/admin", tags=["admin"])

MediaKind = Literal["image", "video", "frame"]


class AdminAssetOut(BaseModel):
    id: UUID
    filename: str
    media_kind: str
    project_id: UUID
    project_name: str | None = None
    library_id: UUID | None
    is_deleted: int
    created_at: datetime | None = None


class AdminAssetPage(BaseModel):
    items: list[AdminAssetOut]
    total: int
    limit: int
    offset: int


class AssetIdIn(BaseModel):
    asset_id: UUID = Field(..., alias="assetId")

    model_config = {"populate_by_name": True}


def _out(row: Asset, *, project_name: str | None = None) -> AdminAssetOut:
    return AdminAssetOut(
        id=row.id,
        filename=row.filename,
        media_kind=row.media_kind,
        project_id=row.project_id,
        project_name=project_name,
        library_id=row.library_id,
        is_deleted=int(row.is_deleted or 0),
        created_at=getattr(row, "created_at", None),
    )


def _load(db: Session, asset_id: UUID) -> Asset:
    row = db.get(Asset, asset_id, execution_options=INCLUDE_DELETED)
    if row is None:
        raise NotFoundError("素材不存在")
    return row


@router.get("/assets", response_model=AdminAssetPage)
def list_admin_assets(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    q: str = Query("", max_length=256),
    media_kind: MediaKind | None = Query(None),
    is_deleted: int = Query(0, ge=0, le=1),
    library_id: UUID | None = Query(None, alias="libraryId"),
    project_id: UUID | None = Query(None, alias="projectId"),
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AdminAssetPage:
    stmt = (
        select(Asset)
        .execution_options(**INCLUDE_DELETED)
        .where(Asset.is_deleted == is_deleted)
    )
    count_stmt = (
        select(func.count())
        .select_from(Asset)
        .execution_options(**INCLUDE_DELETED)
        .where(Asset.is_deleted == is_deleted)
    )
    key = q.strip()
    if key:
        stmt = stmt.where(Asset.filename.ilike(f"%{key}%"))
        count_stmt = count_stmt.where(Asset.filename.ilike(f"%{key}%"))
    if media_kind is not None:
        stmt = stmt.where(Asset.media_kind == media_kind)
        count_stmt = count_stmt.where(Asset.media_kind == media_kind)
    if library_id is not None:
        stmt = stmt.where(Asset.library_id == library_id)
        count_stmt = count_stmt.where(Asset.library_id == library_id)
    if project_id is not None:
        # 主归属库所属项目，或 asset.project_id
        lib_ids = list(
            db.scalars(
                select(Library.id).where(Library.project_id == project_id)
            ).all()
        )
        if lib_ids:
            stmt = stmt.where(
                (Asset.project_id == project_id) | (Asset.library_id.in_(lib_ids))
            )
            count_stmt = count_stmt.where(
                (Asset.project_id == project_id) | (Asset.library_id.in_(lib_ids))
            )
        else:
            stmt = stmt.where(Asset.project_id == project_id)
            count_stmt = count_stmt.where(Asset.project_id == project_id)
    total = db.scalar(count_stmt) or 0
    if hasattr(Asset, "created_at"):
        stmt = stmt.order_by(Asset.created_at.desc())
    rows = list(db.scalars(stmt.limit(limit).offset(offset)).all())
    pmap = project_names(db, {r.project_id for r in rows if r.project_id})
    return AdminAssetPage(
        items=[
            _out(r, project_name=pmap.get(str(r.project_id))) for r in rows
        ],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.post("/assets/soft-delete", status_code=204)
def soft_delete_asset(
    body: AssetIdIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load(db, body.asset_id)
    if row.is_deleted == 1:
        return
    # 仅软删素材行（与 admin/rows 一致）；前台软删过滤即不可见
    mark_deleted(row, actor.id)
    db.commit()
    logger.info("admin_asset_soft_delete asset_id=%s actor=%s", row.id, actor.id)


@router.post("/assets/restore", status_code=204)
def restore_asset(
    body: AssetIdIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load(db, body.asset_id)
    if row.is_deleted != 1:
        raise ValidationAppError("该素材未软删除")
    restore_deleted(row)
    db.commit()
    logger.info("admin_asset_restore asset_id=%s actor=%s", row.id, actor.id)


@router.post("/assets/hard-delete", status_code=204)
def hard_delete_asset(
    body: AssetIdIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load(db, body.asset_id)
    targets = _blob_targets_for_asset(row)
    try:
        with db.begin_nested():
            db.delete(row)
            db.flush()
    except IntegrityError as exc:
        logger.warning(
            "admin_asset_hard_delete_blocked asset_id=%s actor=%s",
            body.asset_id,
            actor.id,
        )
        raise ConflictError("仍有其他行引用，无法物理删除") from exc
    db.commit()
    if targets:
        errors = delete_blobs_best_effort(targets)
        if errors:
            logger.error(
                "admin_asset_hard_delete_blob_errors asset_id=%s errors=%s",
                body.asset_id,
                errors,
            )
    logger.info(
        "admin_asset_hard_delete asset_id=%s actor=%s", body.asset_id, actor.id
    )
