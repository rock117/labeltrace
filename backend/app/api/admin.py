"""平台超管后台：/api/v1/admin。软删、恢复、物理删除。"""

from __future__ import annotations

import json
from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, inspect, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, get_current_user
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.base import Base
from app.db.session import get_db
from app.db.soft_delete import (
    INCLUDE_DELETED,
    mark_deleted,
    parse_pk,
    restore_deleted,
)
from app.models.library import Library
from app.models.project_class import ProjectClass
from app.models.tag import Tag
from app.services.libraries import _blob_targets_for_asset, delete_blobs_best_effort

import app.models  # noqa: F401

logger = get_logger("labeltrace.api.admin")

router = APIRouter(prefix="/admin", tags=["admin"])

_LABELS: dict[str, str] = {
    "users": "用户",
    "system_settings": "系统设置",
    "jobs": "任务",
    "projects": "项目",
    "memberships": "项目成员",
    "libraries": "素材库",
    "library_assets": "素材库挂载",
    "assets": "素材",
    "frame_extract_jobs": "抽帧任务",
    "tags": "标签",
    "asset_tags": "素材标签",
    "dataset_tags": "数据集标签",
    "datasets": "数据集",
    "dataset_class_refs": "数据集类别",
    "project_classes": "YOLO类别",
    "dataset_assets": "数据集成员",
    "dataset_imports": "数据集导入",
    "ingest_runs": "服务器入库",
    "annotations": "标注",
    "dataset_versions": "版本",
    "video_classify_segments": "视频分类段",
    "training_runs": "训练任务",
    "ml_models": "模型",
    "ml_model_files": "模型文件",
    "ml_model_tags": "模型标签",
    "inference_runs": "推测任务",
    "prediction_items": "推测结果",
    "assist_suggestions": "AI辅助建议",
    "assist_models": "AI辅助模型目录",
}


def require_platform_admin(
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> CurrentUser:
    if not user.is_platform_admin:
        raise ForbiddenError("仅平台超管可访问后台")
    return user


def _model(table: str) -> Any:
    tbl = Base.metadata.tables.get(table)
    if tbl is None or table not in _LABELS:
        raise NotFoundError("未知的表")
    for mapper in Base.registry.mappers:
        if mapper.local_table is tbl:
            return mapper.class_
    raise NotFoundError("未知的表")


def _ident(raw: str) -> Any:
    parts = parse_pk(raw)
    if len(parts) == 1:
        return parts[0]
    return parts


def _pk_text(row: Any) -> str:
    mapper = inspect(row).mapper
    values = []
    for col in mapper.primary_key:
        value = getattr(row, col.key)
        values.append(str(value))
    return "|".join(values)


def _cell(value: Any) -> Any:
    if value is None or isinstance(value, (str, int, float, bool)):
        if isinstance(value, str) and len(value) > 180:
            return value[:180] + "…"
        return value
    if isinstance(value, UUID):
        return str(value)
    if isinstance(value, datetime):
        return value.isoformat()
    try:
        return json.loads(json.dumps(value, default=str))
    except TypeError:
        return str(value)


def _row_out(row: Any) -> dict[str, Any]:
    data: dict[str, Any] = {"pk": _pk_text(row)}
    for col in row.__table__.columns:
        if col.name in {"password_hash"}:
            continue
        data[col.name] = _cell(getattr(row, col.key))
    return data


def _name_taken(db: Session, row: Any) -> bool:
    if isinstance(row, Tag):
        hit = db.scalar(
            select(Tag.id).where(
                Tag.project_id == row.project_id,
                Tag.name == row.name,
                Tag.id != row.id,
            )
        )
        return hit is not None
    if isinstance(row, ProjectClass):
        hit = db.scalar(
            select(ProjectClass.id).where(
                ProjectClass.project_id == row.project_id,
                ProjectClass.name == row.name,
                ProjectClass.id != row.id,
            )
        )
        return hit is not None
    if isinstance(row, Library):
        stmt = select(Library.id).where(
            Library.project_id == row.project_id,
            Library.name == row.name,
            Library.id != row.id,
        )
        if row.parent_id is None:
            stmt = stmt.where(Library.parent_id.is_(None))
        else:
            stmt = stmt.where(Library.parent_id == row.parent_id)
        return db.scalar(stmt) is not None
    return False


class TableOut(BaseModel):
    name: str
    label: str


class RowsPage(BaseModel):
    items: list[dict[str, Any]]
    total: int
    limit: int
    offset: int


class RowActionIn(BaseModel):
    table: str = Field(min_length=1, max_length=64)
    pk: str = Field(min_length=1, max_length=200)


@router.get("/tables", response_model=list[TableOut])
def list_tables(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
) -> list[TableOut]:
    return [TableOut(name=name, label=label) for name, label in _LABELS.items()]


@router.get("/rows", response_model=RowsPage)
def list_rows(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    table: str = Query(min_length=1, max_length=64),
    is_deleted: int = Query(0, ge=0, le=1),
    project_id: UUID | None = None,
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> RowsPage:
    model = _model(table)
    stmt = select(model).execution_options(**INCLUDE_DELETED).where(
        model.is_deleted == is_deleted
    )
    count_stmt = (
        select(func.count())
        .select_from(model)
        .execution_options(**INCLUDE_DELETED)
        .where(model.is_deleted == is_deleted)
    )
    if project_id is not None and hasattr(model, "project_id"):
        stmt = stmt.where(model.project_id == project_id)
        count_stmt = count_stmt.where(model.project_id == project_id)
    if hasattr(model, "created_at"):
        stmt = stmt.order_by(model.created_at.desc())
    total = int(db.scalar(count_stmt) or 0)
    rows = list(db.scalars(stmt.limit(limit).offset(offset)).all())
    return RowsPage(
        items=[_row_out(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


def _load(db: Session, table: str, pk: str) -> Any:
    model = _model(table)
    row = db.get(model, _ident(pk), execution_options=INCLUDE_DELETED)
    if row is None:
        raise NotFoundError("行不存在")
    return row


@router.post("/rows/soft-delete", status_code=204)
def soft_delete_row(
    body: RowActionIn,
    user: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load(db, body.table, body.pk)
    if isinstance(row, Tag):
        from app.services.project_tags import delete_project_tag

        db.refresh(row, with_for_update=True)
        delete_project_tag(db, row, user.id)
    else:
        mark_deleted(row, user.id)
    db.commit()
    logger.info(
        "admin_soft_delete table=%s pk=%s user_id=%s",
        body.table,
        body.pk,
        user.id,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="admin.row.soft_delete",
        summary=f"超管软删 {_LABELS.get(body.table, body.table)} {body.pk}",
        actor_user_id=user.id,
        resource_type=body.table,
        resource_id=body.pk,
    )


@router.post("/rows/restore", status_code=204)
def restore_row(
    body: RowActionIn,
    user: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load(db, body.table, body.pk)
    if row.is_deleted != 1:
        raise ValidationAppError("该行未软删除")
    if _name_taken(db, row):
        raise ConflictError("名称已被未删除的行占用")
    restore_deleted(row)
    db.commit()
    logger.info(
        "admin_restore table=%s pk=%s user_id=%s", body.table, body.pk, user.id
    )
    if isinstance(row, Tag):
        from app.services.system_events import record_audit

        record_audit(
            action="tag.restore",
            summary=f"{user.username} 恢复标签「{row.name}」，不恢复旧挂载",
            project_id=row.project_id,
            actor_user_id=user.id,
            resource_type="tag",
            resource_id=body.pk,
        )


def _blob_targets(row: Any) -> list[tuple[str, str]]:
    from app.models.asset import Asset
    from app.models.ml_model_file import MlModelFile

    if isinstance(row, Asset):
        return _blob_targets_for_asset(row)
    if isinstance(row, MlModelFile):
        return [(row.storage_backend, row.storage_key)]
    return []


@router.post("/rows/hard-delete", status_code=204)
def hard_delete_row(
    body: RowActionIn,
    user: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load(db, body.table, body.pk)
    targets = _blob_targets(row)
    try:
        with db.begin_nested():
            db.delete(row)
            db.flush()
    except IntegrityError as exc:
        logger.warning(
            "admin_hard_delete_blocked table=%s pk=%s user_id=%s",
            body.table,
            body.pk,
            user.id,
        )
        raise ConflictError("仍有其他行引用，无法物理删除") from exc
    db.commit()
    if targets:
        errors = delete_blobs_best_effort(targets)
        if errors:
            logger.error(
                "admin_hard_delete_blob_errors table=%s pk=%s errors=%s",
                body.table,
                body.pk,
                errors,
            )
    logger.info(
        "admin_hard_delete table=%s pk=%s user_id=%s",
        body.table,
        body.pk,
        user.id,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="admin.row.hard_delete",
        summary=f"超管硬删 {_LABELS.get(body.table, body.table)} {body.pk}",
        actor_user_id=user.id,
        resource_type=body.table,
        resource_id=body.pk,
    )
