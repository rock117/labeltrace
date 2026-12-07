"""软删除：前台查询隐藏 is_deleted=1，删除只改标记。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import event, select
from sqlalchemy.orm import ORMExecuteState, Session, with_loader_criteria

from app.db.base import SoftDeleteMixin

INCLUDE_DELETED = {"include_deleted": True}


class AppSession(Session):
    def get(self, entity: Any, ident: Any, **kwargs: Any) -> Any:
        opts = dict(kwargs.get("execution_options") or {})
        include = bool(opts.get("include_deleted"))
        obj = super().get(entity, ident, **kwargs)
        if obj is None or include:
            return obj
        if getattr(obj, "is_deleted", 0) == 1:
            return None
        return obj


def install_soft_delete_filter() -> None:
    if getattr(install_soft_delete_filter, "_done", False):
        return

    @event.listens_for(Session, "do_orm_execute")
    def _hide_deleted(execute_state: ORMExecuteState) -> None:
        if not execute_state.is_select:
            return
        if execute_state.is_column_load:
            return
        if not execute_state.is_orm_statement:
            return
        if execute_state.execution_options.get("include_deleted"):
            return
        execute_state.statement = execute_state.statement.options(
            with_loader_criteria(
                SoftDeleteMixin,
                lambda cls: cls.is_deleted == 0,
                include_aliases=True,
            )
        )

    install_soft_delete_filter._done = True  # type: ignore[attr-defined]


def mark_deleted(row: Any, user_id: str | None) -> None:
    if getattr(row, "is_deleted", 0) == 1:
        return
    row.is_deleted = 1
    row.deleted_at = datetime.now(timezone.utc)
    row.deleted_by = user_id


def restore_deleted(row: Any) -> None:
    row.is_deleted = 0
    row.deleted_at = None
    row.deleted_by = None


def mark_asset_deleted(db: Session, asset: Any, user_id: str | None) -> None:
    """标掉素材，以及以前会随素材级联消失的从属行。不碰数据集成员。"""
    from app.models.annotation import Annotation
    from app.models.asset_tag import AssetTag
    from app.models.frame_extract_job import FrameExtractJob
    from app.models.library_asset import LibraryAsset
    from app.models.prediction_item import PredictionItem
    from app.models.video_classify_segment import VideoClassifySegment

    aid = asset.id
    pairs: list[tuple[Any, Any]] = [
        (LibraryAsset, LibraryAsset.asset_id),
        (AssetTag, AssetTag.asset_id),
        (Annotation, Annotation.asset_id),
        (PredictionItem, PredictionItem.asset_id),
        (FrameExtractJob, FrameExtractJob.video_asset_id),
        (VideoClassifySegment, VideoClassifySegment.video_asset_id),
    ]
    for model, col in pairs:
        rows = db.scalars(select(model).where(col == aid)).all()
        for row in rows:
            mark_deleted(row, user_id)
    mark_deleted(asset, user_id)


def parse_pk(raw: str) -> tuple[Any, ...]:
    parts = [p for p in raw.split("|") if p != ""]
    out: list[Any] = []
    for part in parts:
        try:
            out.append(UUID(part))
        except ValueError:
            out.append(part)
    if len(out) == 1:
        return (out[0],)
    return tuple(out)
