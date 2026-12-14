"""平台超管：全站任务列表 / 取消 / 重试。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.admin import require_platform_admin
from app.auth.deps import CurrentUser
from app.core.errors import NotFoundError
from app.core.logging import get_logger
from app.db.session import get_db
from app.jobs.service import JobService, get_job_service
from app.models.job import Job
from app.models.project import Project
from app.services.entity_labels import project_names, user_usernames


def _ilike_contains(raw: str) -> str:
    """用户输入 → ILIKE 子串；转义 % _ \\。"""
    return (
        raw.replace("\\", "\\\\")
        .replace("%", "\\%")
        .replace("_", "\\_")
    )

router = APIRouter(prefix="/admin/jobs", tags=["admin-jobs"])
logger = get_logger("labeltrace.api.admin_jobs")


class AdminJobOut(BaseModel):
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
    result: dict[str, Any] | None = None
    payload: dict[str, Any] | None = None

    model_config = {"from_attributes": True}


class AdminJobsPage(BaseModel):
    items: list[AdminJobOut]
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
    job: Job,
    *,
    include_payload: bool = False,
    project_name: str | None = None,
    created_by_username: str | None = None,
) -> AdminJobOut:
    from app.jobs.labels import job_type_label

    display_name = (job.name or "").strip() or job_type_label(job.job_type)
    return AdminJobOut(
        id=job.id,
        job_type=job.job_type,
        name=display_name,
        status=job.status,
        progress=job.progress,
        error_message=job.error_message,
        project_id=job.project_id,
        project_name=project_name,
        created_by=job.created_by,
        created_by_username=created_by_username,
        cancel_requested=bool(job.cancel_requested),
        pause_requested=bool(getattr(job, "pause_requested", False)),
        attempt=job.attempt,
        created_at=job.created_at,
        started_at=job.started_at,
        finished_at=job.finished_at,
        updated_at=job.updated_at,
        result=job.result,
        payload=_payload_for_out(job, include_payload=include_payload),
    )


def _labels_for_jobs(
    db: Session, jobs: list[Job]
) -> tuple[dict[str, str], dict[str, str]]:
    pmap = project_names(db, {j.project_id for j in jobs if j.project_id})
    umap = user_usernames(db, {j.created_by for j in jobs if j.created_by})
    return pmap, umap


def _get_job(db: Session, job_id: UUID) -> Job:
    job = db.get(Job, job_id)
    if job is None or job.is_deleted:
        raise NotFoundError("任务不存在")
    return job


@router.get("", response_model=AdminJobsPage)
def list_admin_jobs(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    status: Annotated[str | None, Query()] = None,
    job_type: Annotated[str | None, Query()] = None,
    project_id: Annotated[UUID | None, Query()] = None,
    project_name: Annotated[str | None, Query()] = None,
    created_by: Annotated[str | None, Query()] = None,
    orphan_only: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> AdminJobsPage:
    q = select(Job).where(Job.is_deleted == 0)
    pn = (project_name or "").strip()
    joined_project = bool(pn and not orphan_only)
    if joined_project:
        q = q.join(Project, Job.project_id == Project.id).where(
            Project.is_deleted == 0,
            Project.name.ilike(f"%{_ilike_contains(pn)}%", escape="\\"),
        )
        count_q = (
            select(func.count())
            .select_from(Job)
            .join(Project, Job.project_id == Project.id)
            .where(
                Job.is_deleted == 0,
                Project.is_deleted == 0,
                Project.name.ilike(f"%{_ilike_contains(pn)}%", escape="\\"),
            )
        )
    else:
        count_q = select(func.count()).select_from(Job).where(Job.is_deleted == 0)

    if status:
        st = status.strip()
        q = q.where(Job.status == st)
        count_q = count_q.where(Job.status == st)
    if job_type:
        jt = job_type.strip()
        q = q.where(Job.job_type == jt)
        count_q = count_q.where(Job.job_type == jt)
    if orphan_only:
        q = q.where(Job.project_id.is_(None))
        count_q = count_q.where(Job.project_id.is_(None))
    elif not pn and project_id is not None:
        q = q.where(Job.project_id == project_id)
        count_q = count_q.where(Job.project_id == project_id)
    if created_by:
        cb = created_by.strip()
        q = q.where(Job.created_by == cb)
        count_q = count_q.where(Job.created_by == cb)

    total = int(db.scalar(count_q) or 0)
    rows = list(
        db.scalars(
            q.order_by(Job.created_at.desc()).offset(offset).limit(limit)
        ).all()
    )
    pmap, umap = _labels_for_jobs(db, rows)
    return AdminJobsPage(
        items=[
            _out(
                j,
                project_name=pmap.get(str(j.project_id)) if j.project_id else None,
                created_by_username=umap.get(j.created_by) if j.created_by else None,
            )
            for j in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/{job_id}", response_model=AdminJobOut)
def get_admin_job(
    job_id: UUID,
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> AdminJobOut:
    job = _get_job(db, job_id)
    pmap, umap = _labels_for_jobs(db, [job])
    return _out(
        job,
        include_payload=True,
        project_name=pmap.get(str(job.project_id)) if job.project_id else None,
        created_by_username=umap.get(job.created_by) if job.created_by else None,
    )


@router.post("/{job_id}/cancel", response_model=AdminJobOut)
def cancel_admin_job(
    job_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> AdminJobOut:
    job = _get_job(db, job_id)
    job = jobs.cancel(db, job)
    logger.info(
        "admin_job_cancel job_id=%s actor=%s status=%s",
        job_id,
        actor.id,
        job.status,
    )
    pmap, umap = _labels_for_jobs(db, [job])
    return _out(
        job,
        project_name=pmap.get(str(job.project_id)) if job.project_id else None,
        created_by_username=umap.get(job.created_by) if job.created_by else None,
    )


@router.post("/{job_id}/pause", response_model=AdminJobOut)
def pause_admin_job(
    job_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> AdminJobOut:
    job = _get_job(db, job_id)
    job = jobs.pause(db, job)
    logger.info(
        "admin_job_pause job_id=%s actor=%s status=%s",
        job_id,
        actor.id,
        job.status,
    )
    pmap, umap = _labels_for_jobs(db, [job])
    return _out(
        job,
        project_name=pmap.get(str(job.project_id)) if job.project_id else None,
        created_by_username=umap.get(job.created_by) if job.created_by else None,
    )


@router.post("/{job_id}/resume", response_model=AdminJobOut)
def resume_admin_job(
    job_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> AdminJobOut:
    job = _get_job(db, job_id)
    job = jobs.resume(db, job)
    logger.info(
        "admin_job_resume job_id=%s actor=%s status=%s",
        job_id,
        actor.id,
        job.status,
    )
    pmap, umap = _labels_for_jobs(db, [job])
    return _out(
        job,
        project_name=pmap.get(str(job.project_id)) if job.project_id else None,
        created_by_username=umap.get(job.created_by) if job.created_by else None,
    )


@router.post("/{job_id}/retry", response_model=AdminJobOut, status_code=201)
def retry_admin_job(
    job_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> AdminJobOut:
    job = _get_job(db, job_id)
    new_job = jobs.retry(
        db, job, created_by=actor.id, allow_orphan=True
    )
    logger.info(
        "admin_job_retry old_job_id=%s new_job_id=%s actor=%s",
        job_id,
        new_job.id,
        actor.id,
    )
    pmap, umap = _labels_for_jobs(db, [new_job])
    return _out(
        new_job,
        project_name=pmap.get(str(new_job.project_id)) if new_job.project_id else None,
        created_by_username=(
            umap.get(new_job.created_by) if new_job.created_by else None
        ),
    )
