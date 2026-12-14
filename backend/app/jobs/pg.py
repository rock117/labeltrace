"""PgJobBackend：jobs 表作队列（SKIP LOCKED + 租约）。"""

from __future__ import annotations

import socket
import threading
import time
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any
from uuid import UUID

from sqlalchemy import text

from app.core.config import get_settings
from app.core.logging import bind_context, get_logger, reset_context
from app.db.session import SessionLocal
from app.jobs.base import JobBackend
from app.jobs.handlers import get_handler
from app.models.job import Job

logger = get_logger("labeltrace.jobs.pg")


def _worker_id() -> str:
    return f"{socket.gethostname()}:{uuid.uuid4().hex[:8]}"


class PgJobBackend(JobBackend):
    """enqueue 仅依赖 INSERT；本类负责消费循环。"""

    backend_id = "pg"

    def __init__(
        self,
        *,
        poll_interval_sec: float | None = None,
        lease_sec: int | None = None,
        worker_id: str | None = None,
        auto_start: bool = True,
    ) -> None:
        settings = get_settings()
        self._poll_interval = (
            poll_interval_sec
            if poll_interval_sec is not None
            else settings.job_poll_interval_sec
        )
        self._lease_sec = (
            lease_sec if lease_sec is not None else settings.job_lease_sec
        )
        self._worker_id = worker_id or _worker_id()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        if auto_start:
            self.start()

    def enqueue(self, job_id: UUID, job_type: str, payload: dict[str, Any]) -> None:
        # 行已由 JobService 写入 pending；此处只记日志，由 poller claim
        logger.info(
            "job_enqueued job_type=%s payload_keys=%s",
            job_type,
            sorted(payload.keys()),
        )

    def start(self) -> None:
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(
            target=self._loop,
            name=f"lt-pg-worker-{self._worker_id}",
            daemon=True,
        )
        self._thread.start()
        logger.info(
            "pg_worker_started worker_id=%s poll=%.2fs lease=%ss",
            self._worker_id,
            self._poll_interval,
            self._lease_sec,
        )

    def shutdown(self, wait: bool = False) -> None:
        self._stop.set()
        if wait and self._thread is not None:
            self._thread.join(timeout=10)
        logger.info("pg_worker_stopped worker_id=%s", self._worker_id)

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                claimed = self._claim_and_run_one()
                if not claimed:
                    self._stop.wait(self._poll_interval)
            except Exception:
                logger.exception(
                    "pg_worker_loop_error worker_id=%s", self._worker_id
                )
                self._stop.wait(self._poll_interval)

    def _claim_and_run_one(self) -> bool:
        db = SessionLocal()
        tokens: dict = {}
        try:
            now = datetime.now(timezone.utc)
            lease_until = now + timedelta(seconds=self._lease_sec)
            # 达并发上限的类型：不抢新的 pending，仍可回收过期 running。
            # 必须先拿按类型排序的事务 advisory lock，再 count+claim，
            # 否则多 worker「先数后抢」会短暂超限（TOCTOU）。
            from app.services.job_concurrency import (
                LIMITED_JOB_TYPES,
                acquire_job_limit_locks,
                job_types_at_capacity,
            )

            acquire_job_limit_locks(db)
            blocked = [
                t for t in job_types_at_capacity(db) if t in LIMITED_JOB_TYPES
            ]
            # 仅拼接白名单字面量，避免动态 SQL 注入
            if blocked:
                in_list = ", ".join(f"'{t}'" for t in blocked)
                pending_gate = (
                    f"(status = 'pending' AND job_type NOT IN ({in_list}))"
                )
            else:
                pending_gate = "status = 'pending'"
            # 回收过期租约 + 抢一条 pending/过期 running（不含 paused）
            row = db.execute(
                text(
                    f"""
                    WITH candidate AS (
                      SELECT id, status AS prev_status FROM jobs
                      WHERE is_deleted = 0
                        AND status <> 'cancelled'
                        AND status <> 'paused'
                        AND (
                          {pending_gate}
                          OR (
                            status = 'running' AND lease_until IS NOT NULL
                            AND lease_until < :now
                          )
                        )
                      ORDER BY created_at
                      FOR UPDATE SKIP LOCKED
                      LIMIT 1
                    )
                    UPDATE jobs j
                    SET status = 'running',
                        locked_by = :worker_id,
                        lease_until = :lease_until,
                        started_at = COALESCE(j.started_at, :now),
                        attempt = j.attempt + 1,
                        updated_at = :now,
                        error_message = NULL
                    FROM candidate
                    WHERE j.id = candidate.id
                    RETURNING j.id, j.job_type, j.payload, j.attempt,
                              j.cancel_requested, j.pause_requested,
                              candidate.prev_status,
                              (SELECT COUNT(*)::int FROM jobs r
                               WHERE r.is_deleted = 0
                                 AND r.status = 'running'
                                 AND r.job_type = j.job_type) AS running_of_type
                    """
                ),
                {
                    "now": now,
                    "worker_id": self._worker_id,
                    "lease_until": lease_until,
                },
            ).mappings().first()
            if row is None:
                db.commit()
                return False

            job_id = row["id"]
            job_type = row["job_type"]
            payload = dict(row["payload"] or {})
            attempt = row["attempt"]
            cancel_requested = bool(row["cancel_requested"])
            pause_requested = bool(row["pause_requested"])
            prev_status = str(row["prev_status"] or "")
            running_of_type = int(row["running_of_type"] or 0)

            # 二次校验：受限类型若已超限（理论上 advisory lock 下不应发生），
            # 且本行是从 pending 新抢的，则退回 pending，避免超限执行。
            from app.services.job_concurrency import max_running_for_type

            limit = max_running_for_type(db, job_type)
            if (
                limit is not None
                and running_of_type > limit
                and prev_status == "pending"
            ):
                db.execute(
                    text(
                        """
                        UPDATE jobs
                        SET status = 'pending',
                            locked_by = NULL,
                            lease_until = NULL,
                            started_at = NULL,
                            attempt = GREATEST(attempt - 1, 0),
                            updated_at = :now
                        WHERE id = :job_id
                          AND status = 'running'
                          AND locked_by = :worker_id
                        """
                    ),
                    {
                        "now": now,
                        "job_id": job_id,
                        "worker_id": self._worker_id,
                    },
                )
                db.commit()
                logger.warning(
                    "job_claim_reverted_over_limit job_type=%s "
                    "running=%s limit=%s job_id=%s",
                    job_type,
                    running_of_type,
                    limit,
                    job_id,
                )
                return False

            from app.jobs.pause import PAUSABLE_JOB_TYPES

            # 可暂停类型：租约过期回收 → 落 paused，不自动续跑（须手动恢复）
            if (
                prev_status == "running"
                and job_type in PAUSABLE_JOB_TYPES
                and not cancel_requested
            ):
                self._mark_paused(
                    db,
                    job_id,
                    result_patch={
                        "phase": "paused",
                        "pause_reason": "worker_lease_expired",
                        "message": "进程中断，已暂停；请手动恢复以继续剩余项",
                    },
                )
                db.commit()
                logger.info(
                    "job_paused_after_lease_expire job_type=%s job_id=%s",
                    job_type,
                    job_id,
                )
                return True

            db.commit()
            tokens = bind_context(job_id=job_id)
            if cancel_requested:
                logger.info(
                    "job_claim_cancel_finalize job_type=%s attempt=%s",
                    job_type,
                    attempt,
                )
                self._mark_cancelled(db, job_id)
                db.close()
                db = None  # type: ignore[assignment]
                return True
            if pause_requested and job_type in PAUSABLE_JOB_TYPES:
                logger.info(
                    "job_claim_pause_finalize job_type=%s attempt=%s",
                    job_type,
                    attempt,
                )
                self._mark_paused(
                    db,
                    job_id,
                    result_patch={
                        "phase": "paused",
                        "pause_reason": "pause_requested",
                        "message": "已暂停；请手动恢复以继续剩余项",
                    },
                )
                db.close()
                db = None  # type: ignore[assignment]
                return True
            logger.info(
                "job_claimed job_type=%s attempt=%s worker_id=%s "
                "running_of_type=%s",
                job_type,
                attempt,
                self._worker_id,
                running_of_type,
            )
            # 必须先归还 claim 连接，再跑长任务；否则入库/抽帧会占满 QueuePool
            db.close()
            db = None  # type: ignore[assignment]
            self._execute(job_id, job_type, payload)
            return True
        except Exception:
            if db is not None:
                db.rollback()
            logger.exception("job_claim_failed worker_id=%s", self._worker_id)
            raise
        finally:
            reset_context(tokens)
            if db is not None:
                db.close()

    def _execute(
        self, job_id: UUID, job_type: str, payload: dict[str, Any]
    ) -> None:
        from app.jobs.pause import JobPaused

        handler = get_handler(job_type)
        db = SessionLocal()
        try:
            if handler is None:
                msg = f"未注册的任务类型: {job_type}"
                logger.error("job_failed reason=unknown_type job_type=%s", job_type)
                self._mark_failed(db, job_id, msg)
                return
            result = handler(job_id, payload)
            job = db.get(Job, job_id)
            if job is None:
                logger.error("job_missing_after_run")
                return
            if job.cancel_requested or job.status == "cancelled":
                self._mark_cancelled(db, job_id)
                logger.info("job_cancelled_after_run job_type=%s", job_type)
                return
            if job.pause_requested or job.status == "paused":
                self._mark_paused(db, job_id, result_patch=result or {})
                logger.info("job_paused_after_run job_type=%s", job_type)
                return
            job.status = "succeeded"
            job.progress = 1.0
            job.result = result or {}
            job.finished_at = datetime.now(timezone.utc)
            job.locked_by = None
            job.lease_until = None
            job.pause_requested = False
            db.commit()
            logger.info("job_succeeded job_type=%s", job_type)
            from app.services.notifications import notify_job_terminal

            notify_job_terminal(db, job)
        except JobPaused as paused:
            db.rollback()
            self._mark_paused(db, job_id, result_patch=paused.result)
            logger.info("job_paused_by_handler job_type=%s", job_type)
        except Exception as exc:
            logger.exception("job_failed job_type=%s", job_type)
            db.rollback()
            job = db.get(Job, job_id)
            if job is not None and (
                job.cancel_requested or job.status == "cancelled"
            ):
                self._mark_cancelled(db, job_id)
                return
            if job is not None and job.pause_requested:
                self._mark_paused(db, job_id)
                return
            self._mark_failed(db, job_id, str(exc))
        finally:
            db.close()

    def _mark_paused(
        self,
        db: Any,
        job_id: UUID,
        *,
        result_patch: dict[str, Any] | None = None,
    ) -> None:
        job = db.get(Job, job_id)
        if job is None:
            logger.error("job_mark_paused_missing job_id=%s", job_id)
            return
        job.status = "paused"
        job.pause_requested = False
        job.cancel_requested = False
        job.locked_by = None
        job.lease_until = None
        job.finished_at = None
        if result_patch:
            base = dict(job.result or {}) if isinstance(job.result, dict) else {}
            base.update(result_patch)
            if "phase" not in base:
                base["phase"] = "paused"
            job.result = base
        db.commit()

    def _mark_cancelled(self, db: Any, job_id: UUID) -> None:
        job = db.get(Job, job_id)
        if job is None:
            logger.error("job_mark_cancelled_missing job_id=%s", job_id)
            return
        job.status = "cancelled"
        job.cancel_requested = False
        job.pause_requested = False
        job.finished_at = datetime.now(timezone.utc)
        job.locked_by = None
        job.lease_until = None
        db.commit()
        from app.services.notifications import notify_job_terminal

        notify_job_terminal(db, job)

    def _mark_failed(self, db: Any, job_id: UUID, message: str) -> None:
        job = db.get(Job, job_id)
        if job is None:
            logger.error("job_mark_failed_missing job_id=%s", job_id)
            return
        job.status = "failed"
        job.error_message = message[:4000]
        job.finished_at = datetime.now(timezone.utc)
        job.locked_by = None
        job.lease_until = None
        db.commit()
        from app.services.notifications import notify_job_terminal
        from app.services.system_events import record_error

        notify_job_terminal(db, job)
        short = (message or "")[:200]
        record_error(
            action="job.failed",
            summary=f"后台任务失败 {job.job_type}：{short or '(无消息)'}",
            project_id=job.project_id,
            actor_user_id=job.created_by,
            resource_type="job",
            resource_id=job.id,
            job_id=job.id,
            detail={
                "job_type": job.job_type,
                "message": message[:500],
                "attempt": job.attempt,
            },
        )
