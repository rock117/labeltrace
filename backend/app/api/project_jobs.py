"""工作区项目任务中心 API。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import (
    ALL_ROLES,
    CurrentUser,
    get_current_user,
    require_project_role,
)
from app.core.errors import ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.db.session import get_db
from app.jobs.service import JobService, can_manage_job, get_job_service
from app.models.job import Job
from app.models.membership import Membership
from app.services.entity_labels import project_names, user_usernames

router = APIRouter(tags=["project-jobs"])
logger = get_logger("labeltrace.api.project_jobs")


class ProjectJobOut(BaseModel):
    id: UUID
    job_type: str
    name: str = ""
    status: str
    progress: float | None
    error_message: str | None
    project_id: UUID | None
    project_name: str | None = None
    created_by: str | None
    created_by_username: str | None = None
    cancel_requested: bool
    pause_requested: bool = False
    attempt: int
    created_at: datetime
    started_at: datetime | None
    finished_at: datetime | None
    updated_at: datetime
    can_manage: bool
    result: dict[str, Any] | None = None
    payload: dict[str, Any] | None = None

    model_config = {"from_attributes": True}


class ProjectJobsPage(BaseModel):
    items: list[ProjectJobOut]
    total: int
    limit: int
    offset: int


def _payload_for_out(job: Job, *, include_payload: bool) -> dict[str, Any] | None:
    if not include_payload:
        return None
    payload = dict(job.payload or {})
    if job.job_type == "assist_preset_install":
        from app.services.assist_presets import enrich_assist_preset_job_payload

        payload = enrich_assist_preset_job_payload(
            payload, result=job.result if isinstance(job.result, dict) else None
        )
    return payload


def _out(
    db: Session,
    job: Job,
    *,
    user_id: str,
    membership: Membership,
    include_payload: bool = False,
) -> ProjectJobOut:
    from app.jobs.labels import job_type_label

    pmap = project_names(db, {job.project_id} if job.project_id else set())
    umap = user_usernames(db, {job.created_by} if job.created_by else set())
    display_name = (job.name or "").strip() or job_type_label(job.job_type)
    return ProjectJobOut(
        id=job.id,
        job_type=job.job_type,
        name=display_name,
        status=job.status,
        progress=job.progress,
        error_message=job.error_message,
        project_id=job.project_id,
        project_name=pmap.get(str(job.project_id)) if job.project_id else None,
        created_by=job.created_by,
        created_by_username=(
            umap.get(job.created_by) if job.created_by else None
        ),
        cancel_requested=bool(job.cancel_requested),
        pause_requested=bool(getattr(job, "pause_requested", False)),
        attempt=job.attempt,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        updated_at=job.updated_at,
        can_manage=can_manage_job(membership, job, user_id),
        result=job.result,
        payload=_payload_for_out(job, include_payload=include_payload),
    )


def _outs(
    db: Session,
    jobs: list[Job],
    *,
    user_id: str,
    membership: Membership,
) -> list[ProjectJobOut]:
    from app.jobs.labels import job_type_label

    pmap = project_names(db, {j.project_id for j in jobs if j.project_id})
    umap = user_usernames(db, {j.created_by for j in jobs if j.created_by})
    return [
        ProjectJobOut(
            id=j.id,
            job_type=j.job_type,
            name=(j.name or "").strip() or job_type_label(j.job_type),
            status=j.status,
            progress=j.progress,
            error_message=j.error_message,
            project_id=j.project_id,
            project_name=pmap.get(str(j.project_id)) if j.project_id else None,
            created_by=j.created_by,
            created_by_username=(
                umap.get(j.created_by) if j.created_by else None
            ),
            cancel_requested=bool(j.cancel_requested),
            pause_requested=bool(getattr(j, "pause_requested", False)),
            attempt=j.attempt,
            created_at=j.created_at,
            started_at=j.started_at,
            finished_at=j.finished_at,
            updated_at=j.updated_at,
            can_manage=can_manage_job(membership, j, user_id),
            result=j.result,
            payload=None,
        )
        for j in jobs
    ]


def _project_job(db: Session, project_id: UUID, job_id: UUID) -> Job:
    job = db.get(Job, job_id)
    if job is None or job.is_deleted:
        raise NotFoundError("任务不存在")
    if job.project_id != project_id:
        raise NotFoundError("任务不存在")
    return job


@router.get(
    "/projects/{project_id}/jobs",
    response_model=ProjectJobsPage,
)
def list_project_jobs(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    membership: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    status: Annotated[str | None, Query()] = None,
    job_type: Annotated[str | None, Query()] = None,
    mine: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectJobsPage:
    q = select(Job).where(
        Job.project_id == project_id,
        Job.is_deleted == 0,
    )
    count_q = select(func.count()).select_from(Job).where(
        Job.project_id == project_id,
        Job.is_deleted == 0,
    )
    if status:
        st = status.strip()
        q = q.where(Job.status == st)
        count_q = count_q.where(Job.status == st)
    if job_type:
        jt = job_type.strip()
        q = q.where(Job.job_type == jt)
        count_q = count_q.where(Job.job_type == jt)
    if mine:
        q = q.where(Job.created_by == user.id)
        count_q = count_q.where(Job.created_by == user.id)

    total = int(db.scalar(count_q) or 0)
    rows = list(
        db.scalars(
            q.order_by(Job.created_at.desc()).offset(offset).limit(limit)
        ).all()
    )
    return ProjectJobsPage(
        items=_outs(db, rows, user_id=user.id, membership=membership),
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get(
    "/projects/{project_id}/jobs/{job_id}",
    response_model=ProjectJobOut,
)
def get_project_job(
    project_id: UUID,
    job_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    membership: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> ProjectJobOut:
    job = _project_job(db, project_id, job_id)
    return _out(
        db,
        job,
        user_id=user.id,
        membership=membership,
        include_payload=True,
    )


@router.post(
    "/projects/{project_id}/jobs/{job_id}/cancel",
    response_model=ProjectJobOut,
)
def cancel_project_job(
    project_id: UUID,
    job_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    membership: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> ProjectJobOut:
    job = _project_job(db, project_id, job_id)
    if not can_manage_job(membership, job, user.id):
        raise ForbiddenError("无权取消该任务")
    job = jobs.cancel(db, job)
    logger.info(
        "project_job_cancel project_id=%s job_id=%s user_id=%s status=%s",
        project_id,
        job_id,
        user.id,
        job.status,
    )
    return _out(db, job, user_id=user.id, membership=membership)


@router.post(
    "/projects/{project_id}/jobs/{job_id}/pause",
    response_model=ProjectJobOut,
)
def pause_project_job(
    project_id: UUID,
    job_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    membership: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> ProjectJobOut:
    job = _project_job(db, project_id, job_id)
    if not can_manage_job(membership, job, user.id):
        raise ForbiddenError("无权暂停该任务")
    job = jobs.pause(db, job)
    logger.info(
        "project_job_pause project_id=%s job_id=%s user_id=%s",
        project_id,
        job_id,
        user.id,
    )
    return _out(db, job, user_id=user.id, membership=membership)


@router.post(
    "/projects/{project_id}/jobs/{job_id}/resume",
    response_model=ProjectJobOut,
)
def resume_project_job(
    project_id: UUID,
    job_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    membership: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> ProjectJobOut:
    job = _project_job(db, project_id, job_id)
    if not can_manage_job(membership, job, user.id):
        raise ForbiddenError("无权恢复该任务")
    job = jobs.resume(db, job)
    logger.info(
        "project_job_resume project_id=%s job_id=%s user_id=%s",
        project_id,
        job_id,
        user.id,
    )
    return _out(db, job, user_id=user.id, membership=membership)


@router.post(
    "/projects/{project_id}/jobs/{job_id}/retry",
    response_model=ProjectJobOut,
    status_code=201,
)
def retry_project_job(
    project_id: UUID,
    job_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    membership: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> ProjectJobOut:
    job = _project_job(db, project_id, job_id)
    if not can_manage_job(membership, job, user.id):
        raise ForbiddenError("无权重试该任务")
    new_job = jobs.retry(db, job, created_by=user.id)
    logger.info(
        "project_job_retry project_id=%s old_job_id=%s new_job_id=%s user_id=%s",
        project_id,
        job_id,
        new_job.id,
        user.id,
    )
    return _out(db, new_job, user_id=user.id, membership=membership)
