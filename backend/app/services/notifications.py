"""站内通知写入。"""

from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.jobs.labels import job_type_label
from app.models.job import Job
from app.models.notification import Notification

logger = get_logger("labeltrace.notifications")


def notify_job_terminal(db: Session, job: Job) -> None:
    """job 已处于终态且已 commit 后调用；失败只记日志。"""
    if not job.created_by:
        return
    status = job.status
    if status not in ("succeeded", "failed", "cancelled"):
        return
    label = (job.name or "").strip() or job_type_label(job.job_type)
    if status == "succeeded":
        title = f"{label}已完成"
        body = "后台任务已成功结束。"
        if isinstance(job.result, dict) and job.result:
            # 批量自动标注等：附简要统计
            parts = []
            for k in ("done", "failed", "total", "imageCount"):
                if k in job.result:
                    parts.append(f"{k}={job.result[k]}")
            if parts:
                body = "结果：" + "，".join(parts)
    elif status == "failed":
        title = f"{label}失败"
        body = (job.error_message or "任务失败")[:500]
    else:
        title = f"{label}已取消"
        body = "任务已取消。"

    ref: dict[str, Any] = {
        "job_id": str(job.id),
        "job_type": job.job_type,
    }
    if job.project_id is not None:
        ref["project_id"] = str(job.project_id)

    row = Notification(
        user_id=str(job.created_by),
        kind=f"job.{status}",
        title=title,
        body=body,
        ref=ref,
    )
    try:
        db.add(row)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "notify_job_terminal_failed job_id=%s user_id=%s",
            job.id,
            job.created_by,
        )
