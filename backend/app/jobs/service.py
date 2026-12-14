"""JobService：业务只经此入口入队。"""

from __future__ import annotations

from datetime import datetime, timezone
from functools import lru_cache
from typing import Any
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.errors import ConflictError
from app.core.logging import bind_context, get_logger, reset_context
from app.jobs.base import JobBackend
from app.jobs.labels import default_job_name
from app.jobs.pg import PgJobBackend
from app.models.job import Job
from app.models.membership import Membership

logger = get_logger("labeltrace.jobs")

_backend_singleton: JobBackend | None = None


def build_job_backend(backend_id: str | None = None) -> JobBackend:
    bid = (backend_id or get_settings().job_backend).lower()
    if bid == "pg":
        return PgJobBackend()
    raise ValueError(
        f"不支持的 JOB_BACKEND={bid!r}；P0 仅支持 pg。"
        "独立 worker / 可选 redis 见 docs/jobs.md。"
    )


def get_job_backend() -> JobBackend:
    global _backend_singleton
    if _backend_singleton is None:
        _backend_singleton = build_job_backend()
    return _backend_singleton


def reset_job_backend() -> None:
    global _backend_singleton
    if isinstance(_backend_singleton, PgJobBackend):
        _backend_singleton.shutdown(wait=False)
    _backend_singleton = None
    get_job_service.cache_clear()


def can_manage_job(m: Membership, job: Job, user_id: str) -> bool:
    """owner 可管本项目任意任务；annotator 仅自己发起的。"""
    from app.auth.deps import OWNER_ROLES, WRITE_ROLES, has_any_role

    if has_any_role(m, OWNER_ROLES):
        return True
    return bool(job.created_by == user_id and has_any_role(m, WRITE_ROLES))


def job_cancel_requested(db: Session, job_id: UUID) -> bool:
    """Handler 协作点：是否应尽快收尾为 cancelled。"""
    job = db.get(Job, job_id)
    if job is None:
        return True
    if job.status == "cancelled":
        return True
    return bool(job.cancel_requested)


def job_pause_requested(db: Session, job_id: UUID) -> bool:
    """Handler 协作点：是否应尽快收尾为 paused（取消优先）。"""
    job = db.get(Job, job_id)
    if job is None:
        return False
    if job.cancel_requested or job.status == "cancelled":
        return False
    if job.status == "paused":
        return True
    return bool(job.pause_requested)


class JobService:
    def __init__(self, backend: JobBackend | None = None) -> None:
        self._backend = backend or get_job_backend()

    def enqueue(
        self,
        db: Session,
        job_type: str,
        payload: dict[str, Any] | None = None,
        *,
        project_id: UUID | None = None,
        created_by: str | None = None,
        name: str | None = None,
    ) -> Job:
        """创建 pending 行并通知后端；立即返回 job_id。工作区路径应传入归属。

        name 省略时默认为任务类型中文名（见 jobs.labels）。
        """
        job = Job(
            job_type=job_type,
            name=default_job_name(job_type, override=name),
            status="pending",
            payload=payload or {},
            project_id=project_id,
            created_by=created_by,
            cancel_requested=False,
            pause_requested=False,
        )
        db.add(job)
        db.commit()
        db.refresh(job)
        tokens = bind_context(job_id=job.id)
        try:
            logger.info(
                "job_created job_type=%s project_id=%s created_by=%s",
                job_type,
                project_id,
                created_by,
            )
            self._backend.enqueue(job.id, job.job_type, dict(job.payload))
        finally:
            reset_context(tokens)
        return job

    def get(self, db: Session, job_id: UUID) -> Job | None:
        return db.get(Job, job_id)

    def cancel(self, db: Session, job: Job) -> Job:
        """pending/paused → cancelled；running → cancel_requested（终态，不可恢复）。"""
        now = datetime.now(timezone.utc)
        if job.status in ("pending", "paused"):
            status_was = job.status
            job.status = "cancelled"
            job.finished_at = now
            job.locked_by = None
            job.lease_until = None
            job.cancel_requested = False
            job.pause_requested = False
            db.commit()
            db.refresh(job)
            logger.info("job_cancelled status_was=%s job_id=%s", status_was, job.id)
            from app.services.notifications import notify_job_terminal

            notify_job_terminal(db, job)
            db.refresh(job)
            return job
        if job.status == "running":
            job.cancel_requested = True
            job.pause_requested = False
            db.commit()
            db.refresh(job)
            logger.info("job_cancel_requested job_id=%s", job.id)
            try:
                self._backend.cancel(job.id)
            except Exception:
                logger.exception("job_backend_cancel_failed job_id=%s", job.id)
            return job
        raise ConflictError(
            f"无法取消状态为 {job.status} 的任务",
            details={"status": job.status},
        )

    def pause(self, db: Session, job: Job) -> Job:
        """running → pause_requested；可暂停类型在条目间隙收尾为 paused。"""
        from app.jobs.pause import PAUSABLE_JOB_TYPES

        if job.job_type not in PAUSABLE_JOB_TYPES:
            raise ConflictError(
                "该任务类型不支持暂停",
                details={"job_type": job.job_type},
            )
        if job.status != "running":
            raise ConflictError(
                f"仅进行中的任务可暂停（当前 {job.status}）",
                details={"status": job.status},
            )
        if job.cancel_requested:
            raise ConflictError("任务已在取消中，无法暂停")
        job.pause_requested = True
        db.commit()
        db.refresh(job)
        logger.info("job_pause_requested job_id=%s job_type=%s", job.id, job.job_type)
        return job

    def resume(self, db: Session, job: Job) -> Job:
        """paused → pending，同一 job 续跑剩余项；须手动调用，不自动恢复。"""
        from app.jobs.pause import PAUSABLE_JOB_TYPES

        if job.job_type not in PAUSABLE_JOB_TYPES:
            raise ConflictError(
                "该任务类型不支持恢复",
                details={"job_type": job.job_type},
            )
        if job.status != "paused":
            raise ConflictError(
                f"仅已暂停的任务可恢复（当前 {job.status}）",
                details={"status": job.status},
            )
        job.status = "pending"
        job.pause_requested = False
        job.cancel_requested = False
        job.locked_by = None
        job.lease_until = None
        job.finished_at = None
        job.error_message = None
        db.commit()
        db.refresh(job)
        logger.info("job_resumed_to_pending job_id=%s job_type=%s", job.id, job.job_type)
        self._backend.enqueue(job.id, job.job_type, dict(job.payload or {}))
        return job

    def retry(
        self,
        db: Session,
        job: Job,
        *,
        created_by: str,
        allow_orphan: bool = False,
    ) -> Job:
        """对 failed/cancelled 新建一条同 type/payload/project 的任务。

        paused 请用 resume（同一任务续跑）；工作区路径默认拒绝无 project_id；
        超管可 allow_orphan=True。
        """
        if job.status not in ("failed", "cancelled"):
            raise ConflictError(
                "仅 failed / cancelled 任务可重试；已暂停请用「恢复」",
                details={"status": job.status},
            )
        if job.project_id is None and not allow_orphan:
            raise ConflictError("无项目归属的任务不可在工作区重试")
        payload = dict(job.payload or {})
        if job.job_type == "assist_preset_install":
            from app.services.assist_presets import enrich_assist_preset_job_payload

            payload = enrich_assist_preset_job_payload(
                payload, result=job.result if isinstance(job.result, dict) else None
            )
        retry_name = (job.name or "").strip() or None
        return self.enqueue(
            db,
            job.job_type,
            payload,
            project_id=job.project_id,
            created_by=created_by,
            name=retry_name,
        )


@lru_cache
def get_job_service() -> JobService:
    return JobService()
