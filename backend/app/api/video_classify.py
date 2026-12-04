"""视频分类时间段 API。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.deps import (
    WRITE_ROLES,
    CurrentUser,
    get_current_user,
    get_membership,
    has_any_role,
)
from app.core.errors import ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.db.session import get_db
from app.jobs.service import JobService, get_job_service
from app.models.dataset import Dataset
from app.models.video_classify_segment import VideoClassifySegment
from app.services import video_classify as svc

router = APIRouter(tags=["video-classify"])
logger = get_logger("labeltrace.api.video_classify")


class SegmentCreate(BaseModel):
    video_asset_id: UUID
    class_id: UUID
    start_ms: int = Field(..., ge=0)
    end_ms: int = Field(..., ge=1)
    interval_ms: int = Field(default=1000, ge=1)
    max_frames: int | None = Field(default=60, ge=1)


class SegmentPatch(BaseModel):
    class_id: UUID | None = None
    start_ms: int | None = Field(default=None, ge=0)
    end_ms: int | None = Field(default=None, ge=1)
    interval_ms: int | None = Field(default=None, ge=1)
    max_frames: int | None = Field(default=None, ge=1)
    clear_max_frames: bool = False


class SegmentOut(BaseModel):
    id: UUID
    dataset_id: UUID
    video_asset_id: UUID
    class_id: UUID
    start_ms: int
    end_ms: int
    interval_ms: int
    max_frames: int | None
    status: str
    stats: dict[str, Any]
    error_message: str | None
    job_id: UUID | None
    created_by: str
    created_at: datetime | None = None

    model_config = {"from_attributes": True}


def _require_dataset_member(
    db: Session, dataset_id: UUID, user: CurrentUser, *, write: bool = False
) -> Dataset:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    if write and not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    return ds


def _require_segment_member(
    db: Session, segment_id: UUID, user: CurrentUser, *, write: bool = False
) -> VideoClassifySegment:
    row = db.get(VideoClassifySegment, segment_id)
    if row is None:
        raise NotFoundError("分类时间段不存在")
    _require_dataset_member(db, row.dataset_id, user, write=write)
    return row


@router.get(
    "/datasets/{dataset_id}/video-classify-segments",
    response_model=list[SegmentOut],
)
def list_segments(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    video_asset_id: Annotated[UUID | None, Query()] = None,
) -> list[VideoClassifySegment]:
    _require_dataset_member(db, dataset_id, user)
    return svc.list_segments(
        db, dataset_id=dataset_id, video_asset_id=video_asset_id
    )


@router.post(
    "/datasets/{dataset_id}/video-classify-segments",
    response_model=SegmentOut,
    status_code=201,
)
def create_segment(
    dataset_id: UUID,
    body: SegmentCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> VideoClassifySegment:
    _require_dataset_member(db, dataset_id, user, write=True)
    return svc.create_segment(
        db,
        dataset_id=dataset_id,
        video_asset_id=body.video_asset_id,
        class_id=body.class_id,
        start_ms=body.start_ms,
        end_ms=body.end_ms,
        interval_ms=body.interval_ms,
        max_frames=body.max_frames,
        user_id=user.id,
        enqueue_job=None,
    )


@router.patch(
    "/video-classify-segments/{segment_id}",
    response_model=SegmentOut,
)
def patch_segment(
    segment_id: UUID,
    body: SegmentPatch,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> VideoClassifySegment:
    _require_segment_member(db, segment_id, user, write=True)
    max_frames_set = body.clear_max_frames or "max_frames" in body.model_fields_set
    max_frames = None if body.clear_max_frames else body.max_frames
    return svc.update_segment(
        db,
        segment_id=segment_id,
        user_id=user.id,
        class_id=body.class_id,
        start_ms=body.start_ms,
        end_ms=body.end_ms,
        interval_ms=body.interval_ms,
        max_frames=max_frames,
        max_frames_set=max_frames_set,
    )


@router.delete("/video-classify-segments/{segment_id}", status_code=204)
def delete_segment(
    segment_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    _require_segment_member(db, segment_id, user, write=True)
    svc.delete_segment(db, segment_id=segment_id, user_id=user.id)


@router.post(
    "/video-classify-segments/{segment_id}/sample",
    response_model=SegmentOut,
)
def sample_segment(
    segment_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> VideoClassifySegment:
    _require_segment_member(db, segment_id, user, write=True)
    return svc.enqueue_sample(
        db,
        segment_id=segment_id,
        user_id=user.id,
        enqueue_job=jobs.enqueue,
    )
