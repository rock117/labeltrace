"""按任务类型限制同时 running 数；库内 jobs_config 可改，默认 10。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.job import Job

logger = get_logger("labeltrace.jobs.concurrency")

# 受并发限制的类型 → 配置键
LIMITED_JOB_TYPES: dict[str, str] = {
    "assist_batch": "assist_batch_max_running",
    "model_train": "model_train_max_running",
}

JOBS_CONFIG_KEYS: tuple[str, ...] = tuple(LIMITED_JOB_TYPES.values())

DEFAULT_MAX_RUNNING = 10
MIN_MAX_RUNNING = 1
MAX_MAX_RUNNING = 500


def default_jobs_config() -> dict[str, int]:
    return {k: DEFAULT_MAX_RUNNING for k in JOBS_CONFIG_KEYS}


def _parse_overrides(raw: str | None) -> dict[str, int] | None:
    if raw is None:
        return None
    text = (raw or "").strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        logger.warning("jobs_config_json_invalid err=%s", e)
        return None
    if not isinstance(data, dict):
        logger.warning("jobs_config_not_object")
        return None
    out: dict[str, int] = {}
    for k in JOBS_CONFIG_KEYS:
        if k not in data:
            continue
        try:
            n = int(data[k])
        except (TypeError, ValueError):
            logger.warning("jobs_config_bad_int key=%s raw=%r", k, data[k])
            continue
        out[k] = max(MIN_MAX_RUNNING, min(MAX_MAX_RUNNING, n))
    return out or None


def load_jobs_overrides(db: Session | None) -> dict[str, int] | None:
    if db is None:
        from app.db.session import SessionLocal

        session = SessionLocal()
        try:
            return load_jobs_overrides(session)
        finally:
            session.close()
    from app.models.system_setting import SystemSetting

    row = db.get(SystemSetting, 1)
    if row is None:
        return None
    return _parse_overrides(getattr(row, "jobs_config", None))


def effective_jobs_config(db: Session | None = None) -> dict[str, int]:
    base = default_jobs_config()
    overrides = load_jobs_overrides(db)
    if not overrides:
        return base
    merged = dict(base)
    merged.update(overrides)
    return merged


def jobs_field_sources(db: Session | None = None) -> dict[str, str]:
    overrides = load_jobs_overrides(db) or {}
    return {
        k: ("database" if k in overrides else "default") for k in JOBS_CONFIG_KEYS
    }


def dump_jobs_overrides(overrides: dict[str, int]) -> str:
    return json.dumps(overrides, ensure_ascii=False, sort_keys=True)


def normalize_jobs_override_value(key: str, raw: Any) -> int:
    if key not in JOBS_CONFIG_KEYS:
        raise ValueError(f"未知配置项：{key}")
    try:
        n = int(str(raw).strip())
    except (TypeError, ValueError) as e:
        raise ValueError(f"{key} 须为正整数") from e
    if n < MIN_MAX_RUNNING or n > MAX_MAX_RUNNING:
        raise ValueError(
            f"{key} 须在 {MIN_MAX_RUNNING}–{MAX_MAX_RUNNING} 之间"
        )
    return n


def max_running_for_type(db: Session | None, job_type: str) -> int | None:
    """返回该类型上限；不受限类型返回 None。"""
    key = LIMITED_JOB_TYPES.get(job_type)
    if key is None:
        return None
    return int(effective_jobs_config(db).get(key, DEFAULT_MAX_RUNNING))


def count_running(db: Session, job_type: str) -> int:
    return int(
        db.scalar(
            select(func.count())
            .select_from(Job)
            .where(
                Job.is_deleted == 0,
                Job.status == "running",
                Job.job_type == job_type,
            )
        )
        or 0
    )


def job_types_at_capacity(db: Session) -> list[str]:
    """当前已达并发上限、不应再 claim pending 的类型。"""
    cfg = effective_jobs_config(db)
    blocked: list[str] = []
    for job_type, key in LIMITED_JOB_TYPES.items():
        limit = int(cfg.get(key, DEFAULT_MAX_RUNNING))
        if count_running(db, job_type) >= limit:
            blocked.append(job_type)
    return blocked


def acquire_job_limit_locks(db: Session) -> None:
    """按类型名字典序获取事务级 advisory lock，串行化「数 running + claim」。

    必须在同一事务内于 count / claim 之前调用；commit/rollback 后自动释放。
    排序取值避免多类型加锁死锁。
    """
    from sqlalchemy import text

    for job_type in sorted(LIMITED_JOB_TYPES.keys()):
        # hashtext → int4；pg_advisory_xact_lock(int4) 足够区分类型
        db.execute(
            text("SELECT pg_advisory_xact_lock(hashtext(:k))"),
            {"k": f"labeltrace.job_limit.{job_type}"},
        )
