"""抽帧任务与候选帧审查 API。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session, aliased

from app.auth.deps import (
    WRITE_ROLES,
    CurrentUser,
    get_current_user,
    get_membership,
    has_any_role,
)
from app.core.errors import ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.jobs.service import JobService, get_job_service
from app.models.asset import Asset
from app.models.dataset_asset import DatasetAsset
from app.models.frame_extract_job import FrameExtractJob
from app.models.library import Library
from app.models.library_asset import LibraryAsset
from app.models.project import Project
from app.services.extract import (
    batch_delete_frames,
    create_extract_job,
    frame_time_ms,
    list_extract_frames,
)

router = APIRouter(tags=["extract"])
logger = get_logger("labeltrace.api.extract")


class ExtractCreate(BaseModel):
    mode: Literal["stride_frames", "interval_ms"]
    stride: int | None = None
    interval_ms: int | None = None
    max_frames: int | None = Field(default=None, ge=1)


class ExtractJobOut(BaseModel):
    id: UUID
    project_id: UUID
    video_asset_id: UUID
    job_id: UUID | None
    name: str | None = None
    mode: str
    stride: int | None
    interval_ms: int | None
    options: dict
    status: str
    stats: dict
    error_message: str | None
    created_by: str

    model_config = {"from_attributes": True}


class ExtractJobPatch(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)


class ProjectExtractJobOut(BaseModel):
    """项目级抽帧任务列表项：供数据集页多选加入 / 抽帧素材页筛选。"""

    id: UUID
    project_id: UUID
    video_asset_id: UUID
    video_filename: str | None
    name: str | None = None
    mode: str
    stride: int | None
    interval_ms: int | None
    status: str
    stats: dict
    remaining_frame_count: int
    in_dataset_count: int | None = None
    created_by: str
    created_at: datetime | None = None


class ProjectExtractFrameOut(BaseModel):
    """项目级抽帧结果一行：来源库取视频挂载（见 list_project_extract_frames 注释）。"""

    asset_id: UUID
    filename: str
    created_at: datetime | None
    library_id: UUID | None
    library_name: str | None
    extract_job_id: UUID
    extract_job_name: str | None
    extract_job_mode: str
    extract_job_stride: int | None = None
    extract_job_interval_ms: int | None = None
    video_asset_id: UUID
    video_filename: str | None = None
    frame_index: int | None = None
    time_ms: int | None = None


class ProjectExtractFramesPage(BaseModel):
    items: list[ProjectExtractFrameOut]
    total: int
    limit: int
    offset: int


def _source_library_id_expr(asset_id_col):  # type: ignore[no-untyped-def]
    """Deterministic 来源素材库 for one asset_id column (video preferred; frame fallback).

    Explicit fields only — no path guessing:
    1. Prefer Asset.library_id when library_assets still has (asset_id, that library_id).
    2. Else earliest library_assets row by (created_at ASC, library_id ASC).
    Returns a scalar subquery of library_id (nullable).
    """
    primary = (
        select(LibraryAsset.library_id)
        .join(Asset, Asset.id == LibraryAsset.asset_id)
        .where(
            LibraryAsset.asset_id == asset_id_col,
            Asset.library_id == LibraryAsset.library_id,
        )
        .limit(1)
        .scalar_subquery()
    )
    earliest = (
        select(LibraryAsset.library_id)
        .where(LibraryAsset.asset_id == asset_id_col)
        .order_by(LibraryAsset.created_at.asc(), LibraryAsset.library_id.asc())
        .limit(1)
        .scalar_subquery()
    )
    return func.coalesce(primary, earliest)


class FrameCandidateOut(BaseModel):
    id: UUID
    frame_index: int | None
    time_ms: int
    time_label: str
    filename: str
    extract_job_id: UUID | None
    parent_video_id: UUID | None


class FrameCandidatesPage(BaseModel):
    items: list[FrameCandidateOut]
    total: int
    limit: int
    offset: int


class BatchDeleteIn(BaseModel):
    asset_ids: list[UUID] = Field(..., min_length=1)


def _fmt_time(ms: int) -> str:
    total_s = ms / 1000.0
    m = int(total_s // 60)
    s = total_s - m * 60
    return f"{m:02d}:{s:06.3f}"


@router.post(
    "/assets/{video_asset_id}/extract-jobs",
    response_model=ExtractJobOut,
    status_code=201,
)
def start_extract(
    video_asset_id: UUID,
    body: ExtractCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> FrameExtractJob:
    video = db.get(Asset, video_asset_id)
    if video is None:
        raise NotFoundError("视频不存在")
    m = get_membership(db, video.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")

    options = {}
    if body.max_frames is not None:
        options["max_frames"] = body.max_frames

    extract = create_extract_job(
        db,
        video_asset_id=video_asset_id,
        mode=body.mode,
        stride=body.stride,
        interval_ms=body.interval_ms,
        options=options,
        user_id=user.id,
        enqueue_job=jobs.enqueue,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="extract.start",
        summary=f"启动抽帧「{extract.name or extract.id}」",
        project_id=video.project_id,
        actor_user_id=user.id,
        resource_type="frame_extract_job",
        resource_id=extract.id,
        detail={
            "mode": body.mode,
            "video_asset_id": str(video_asset_id),
            "job_id": str(extract.job_id) if extract.job_id else None,
        },
    )
    return extract


@router.get(
    "/assets/{video_asset_id}/extract-jobs",
    response_model=list[ExtractJobOut],
)
def list_video_extract_jobs(
    video_asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[FrameExtractJob]:
    """某视频下的抽帧任务（新→旧）；候选帧只通过任务访问，不进目录主列表。"""
    video = db.get(Asset, video_asset_id)
    if video is None:
        raise NotFoundError("视频不存在")
    m = get_membership(db, video.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return list(
        db.scalars(
            select(FrameExtractJob)
            .where(FrameExtractJob.video_asset_id == video_asset_id)
            .order_by(FrameExtractJob.created_at.desc())
        ).all()
    )


class ProjectExtractJobsPage(BaseModel):
    items: list[ProjectExtractJobOut]
    total: int
    limit: int
    offset: int


@router.get(
    "/projects/{project_id}/extract-jobs",
    response_model=ProjectExtractJobsPage,
)
def list_project_extract_jobs(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    status: Annotated[
        Literal["succeeded", "failed", "pending", "running", "all"] | None,
        Query(description="按状态筛选；默认 succeeded；all=不限"),
    ] = "succeeded",
    library_id: Annotated[
        UUID | None,
        Query(description="仅返回该素材库可见视频上的抽帧任务"),
    ] = None,
    dataset_id: Annotated[
        UUID | None,
        Query(description="若提供，附带该数据集中已引用的帧数"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectExtractJobsPage:
    """项目内抽帧任务（新→旧）分页，供数据集页按任务多选加入数据集（D14）。"""
    if db.get(Project, project_id) is None:
        raise NotFoundError("项目不存在")
    m = get_membership(db, project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")

    base = select(FrameExtractJob).where(FrameExtractJob.project_id == project_id)
    if library_id is not None:
        lib = db.get(Library, library_id)
        if lib is None or lib.project_id != project_id:
            raise NotFoundError("素材库不存在")
        base = base.join(
            LibraryAsset,
            LibraryAsset.asset_id == FrameExtractJob.video_asset_id,
        ).where(LibraryAsset.library_id == library_id)
    if status is not None and status != "all":
        base = base.where(FrameExtractJob.status == status)
    total = int(
        db.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    jobs = list(
        db.scalars(
            base.order_by(FrameExtractJob.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    if not jobs:
        return ProjectExtractJobsPage(
            items=[], total=total, limit=limit, offset=offset
        )

    video_ids = {j.video_asset_id for j in jobs}
    videos = {
        a.id: a
        for a in db.scalars(select(Asset).where(Asset.id.in_(video_ids))).all()
    }
    job_ids = [j.id for j in jobs]
    remaining_rows = db.execute(
        select(Asset.extract_job_id, func.count())
        .where(
            Asset.extract_job_id.in_(job_ids),
            Asset.media_kind == "frame",
        )
        .group_by(Asset.extract_job_id)
    ).all()
    remaining_map = {row[0]: int(row[1]) for row in remaining_rows}

    in_dataset_map: dict[UUID, int] = {}
    if dataset_id is not None:
        in_rows = db.execute(
            select(Asset.extract_job_id, func.count())
            .join(
                DatasetAsset,
                DatasetAsset.asset_id == Asset.id,
            )
            .where(
                DatasetAsset.dataset_id == dataset_id,
                Asset.extract_job_id.in_(job_ids),
                Asset.media_kind == "frame",
            )
            .group_by(Asset.extract_job_id)
        ).all()
        in_dataset_map = {row[0]: int(row[1]) for row in in_rows}

    out: list[ProjectExtractJobOut] = []
    for j in jobs:
        video = videos.get(j.video_asset_id)
        out.append(
            ProjectExtractJobOut(
                id=j.id,
                project_id=j.project_id,
                video_asset_id=j.video_asset_id,
                video_filename=video.filename if video else None,
                name=j.name,
                mode=j.mode,
                stride=j.stride,
                interval_ms=j.interval_ms,
                status=j.status,
                stats=j.stats or {},
                remaining_frame_count=remaining_map.get(j.id, 0),
                in_dataset_count=(
                    in_dataset_map.get(j.id, 0) if dataset_id is not None else None
                ),
                created_by=j.created_by,
                created_at=j.created_at,
            )
        )
    return ProjectExtractJobsPage(
        items=out, total=total, limit=limit, offset=offset
    )


@router.get(
    "/projects/{project_id}/extract-frames",
    response_model=ProjectExtractFramesPage,
)
def list_project_extract_frames(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    library_id: Annotated[
        UUID | None,
        Query(description="按来源素材库筛选（视频挂载解析结果，见函数注释）"),
    ] = None,
    extract_job_id: Annotated[
        UUID | None,
        Query(description="仅该抽帧任务产出的帧"),
    ] = None,
    video_asset_id: Annotated[
        UUID | None,
        Query(description="仅该源视频上抽帧任务产出的帧"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectExtractFramesPage:
    """项目内抽帧结果分页（新→旧）。

    行 = media_kind=frame 且 extract_job_id 非空的 Asset，关联 FrameExtractJob。
    来源素材库：优先视频在 library_assets 上的归属（Asset.library_id 若仍挂载则用它，
    否则最早挂载行）；视频无挂载时再看帧自身挂载。禁止用路径猜测。
    筛选 library_id 与展示用同一解析结果，保证一致。
    """
    if db.get(Project, project_id) is None:
        raise NotFoundError("项目不存在")
    m = get_membership(db, project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")

    if library_id is not None:
        lib = db.get(Library, library_id)
        if lib is None or lib.project_id != project_id:
            raise NotFoundError("素材库不存在")
    if extract_job_id is not None:
        job = db.get(FrameExtractJob, extract_job_id)
        if job is None or job.project_id != project_id:
            raise NotFoundError("抽帧任务不存在")
    if video_asset_id is not None:
        video_row = db.get(Asset, video_asset_id)
        if (
            video_row is None
            or video_row.project_id != project_id
            or video_row.media_kind != "video"
        ):
            raise NotFoundError("源视频不存在")

    Video = aliased(Asset)
    # 优先视频解析库；无则帧自身（极少；frame 通常 library_visible=false）
    resolved_library_id = func.coalesce(
        _source_library_id_expr(FrameExtractJob.video_asset_id),
        _source_library_id_expr(Asset.id),
    )

    base = (
        select(
            Asset,
            FrameExtractJob,
            Video,
            resolved_library_id.label("resolved_library_id"),
        )
        .join(
            FrameExtractJob,
            FrameExtractJob.id == Asset.extract_job_id,
        )
        .join(Video, Video.id == FrameExtractJob.video_asset_id)
        .where(
            Asset.project_id == project_id,
            Asset.media_kind == "frame",
            Asset.extract_job_id.is_not(None),
            FrameExtractJob.project_id == project_id,
        )
    )
    if extract_job_id is not None:
        base = base.where(Asset.extract_job_id == extract_job_id)
    if video_asset_id is not None:
        base = base.where(FrameExtractJob.video_asset_id == video_asset_id)
    if library_id is not None:
        base = base.where(resolved_library_id == library_id)

    count_q = select(func.count()).select_from(base.subquery())
    total = int(db.scalar(count_q) or 0)

    rows = list(
        db.execute(
            base.order_by(Asset.created_at.desc(), Asset.id.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    if not rows:
        return ProjectExtractFramesPage(
            items=[], total=total, limit=limit, offset=offset
        )

    lib_ids = {
        r.resolved_library_id for r in rows if r.resolved_library_id is not None
    }
    lib_names: dict[UUID, str] = {}
    if lib_ids:
        for lib in db.scalars(select(Library).where(Library.id.in_(lib_ids))).all():
            lib_names[lib.id] = lib.name

    items: list[ProjectExtractFrameOut] = []
    for row in rows:
        frame: Asset = row[0]
        job: FrameExtractJob = row[1]
        video: Asset = row[2]
        rid: UUID | None = row.resolved_library_id
        items.append(
            ProjectExtractFrameOut(
                asset_id=frame.id,
                filename=frame.filename,
                created_at=frame.created_at,
                library_id=rid,
                library_name=lib_names.get(rid) if rid else None,
                extract_job_id=job.id,
                extract_job_name=job.name,
                extract_job_mode=job.mode,
                extract_job_stride=job.stride,
                extract_job_interval_ms=job.interval_ms,
                video_asset_id=job.video_asset_id,
                video_filename=video.filename if video else None,
                frame_index=frame.frame_index,
                time_ms=frame_time_ms(frame, video),
            )
        )
    return ProjectExtractFramesPage(
        items=items, total=total, limit=limit, offset=offset
    )


@router.get("/extract-jobs/{extract_job_id}", response_model=ExtractJobOut)
def get_extract_job(
    extract_job_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> FrameExtractJob:
    job = db.get(FrameExtractJob, extract_job_id)
    if job is None:
        raise NotFoundError("抽帧任务不存在")
    m = get_membership(db, job.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return job


@router.patch("/extract-jobs/{extract_job_id}", response_model=ExtractJobOut)
def patch_extract_job(
    extract_job_id: UUID,
    body: ExtractJobPatch,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> FrameExtractJob:
    job = db.get(FrameExtractJob, extract_job_id)
    if job is None:
        raise NotFoundError("抽帧任务不存在")
    m = get_membership(db, job.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    name = body.name.strip()
    if not name:
        raise ValidationAppError("名称不能为空")
    job.name = name[:256]
    db.commit()
    db.refresh(job)
    logger.info(
        "extract_job_renamed extract_job_id=%s name=%s",
        extract_job_id,
        job.name,
    )
    return job


@router.get(
    "/extract-jobs/{extract_job_id}/frames",
    response_model=FrameCandidatesPage,
)
def list_frames(
    extract_job_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> FrameCandidatesPage:
    job = db.get(FrameExtractJob, extract_job_id)
    if job is None:
        raise NotFoundError("抽帧任务不存在")
    m = get_membership(db, job.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    video = db.get(Asset, job.video_asset_id)
    frames, total = list_extract_frames(
        db, extract_job_id, limit=limit, offset=offset
    )
    out: list[FrameCandidateOut] = []
    for f in frames:
        tms = frame_time_ms(f, video)
        out.append(
            FrameCandidateOut(
                id=f.id,
                frame_index=f.frame_index,
                time_ms=tms,
                time_label=_fmt_time(tms),
                filename=f.filename,
                extract_job_id=f.extract_job_id,
                parent_video_id=f.parent_video_id,
            )
        )
    return FrameCandidatesPage(
        items=out, total=total, limit=limit, offset=offset
    )


@router.post("/extract-jobs/{extract_job_id}/frames/batch-delete")
def batch_delete(
    extract_job_id: UUID,
    body: BatchDeleteIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict:
    job = db.get(FrameExtractJob, extract_job_id)
    if job is None:
        raise NotFoundError("抽帧任务不存在")
    m = get_membership(db, job.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    return batch_delete_frames(
        db,
        extract_job_id=extract_job_id,
        asset_ids=body.asset_ids,
        user_id=user.id,
    )
