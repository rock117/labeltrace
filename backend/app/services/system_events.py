"""系统事件写入：操作审计与关键错误（尽力而为，失败只打 logger）。"""

from __future__ import annotations

import traceback
from typing import Any
from uuid import UUID

from app.core.logging import get_logger, job_id_ctx, request_id_ctx, user_id_ctx
from app.db.session import SessionLocal
from app.models.system_event import SystemEvent

logger = get_logger("labeltrace.system_events")

_DETAIL_MAX = 8000
_SUMMARY_MAX = 512
_SENSITIVE_KEYS = frozenset(
    {"password", "token", "access_token", "refresh_token", "authorization", "secret", "api_key"}
)


def _scrub(obj: Any) -> Any:
    if isinstance(obj, dict):
        out: dict[str, Any] = {}
        for k, v in obj.items():
            if str(k).lower() in _SENSITIVE_KEYS:
                out[str(k)] = "[redacted]"
            else:
                out[str(k)] = _scrub(v)
        return out
    if isinstance(obj, list):
        return [_scrub(x) for x in obj[:50]]
    if isinstance(obj, str) and len(obj) > 2000:
        return obj[:2000] + "…"
    return obj


def _truncate_detail(detail: dict[str, Any] | None) -> dict[str, Any]:
    clean = _scrub(detail or {})
    raw = str(clean)
    if len(raw) <= _DETAIL_MAX:
        return clean if isinstance(clean, dict) else {"value": clean}
    # 保底：只留短 message
    msg = ""
    if isinstance(clean, dict):
        msg = str(clean.get("message") or clean.get("type") or "")[:500]
    return {"truncated": True, "message": msg or "detail truncated"}


def _insert(**kwargs: Any) -> None:
    db = SessionLocal()
    try:
        summary = str(kwargs.get("summary") or "")[:_SUMMARY_MAX]
        kwargs["summary"] = summary or "(empty)"
        kwargs["detail"] = _truncate_detail(kwargs.get("detail"))
        if not kwargs.get("request_id"):
            rid = request_id_ctx.get()
            if rid:
                kwargs["request_id"] = rid
        if not kwargs.get("actor_user_id"):
            uid = user_id_ctx.get()
            if uid:
                kwargs["actor_user_id"] = uid
        if not kwargs.get("job_id"):
            jid = job_id_ctx.get()
            if jid:
                try:
                    kwargs["job_id"] = UUID(str(jid))
                except ValueError:
                    pass
        db.add(SystemEvent(**kwargs))
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "system_event_write_failed kind=%s action=%s",
            kwargs.get("kind"),
            kwargs.get("action"),
        )
    finally:
        db.close()


def record_audit(
    *,
    action: str,
    summary: str,
    project_id: UUID | str | None = None,
    actor_user_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | UUID | None = None,
    outcome: str = "succeeded",
    detail: dict[str, Any] | None = None,
    request_id: str | None = None,
    level: str = "info",
) -> None:
    pid = UUID(str(project_id)) if project_id else None
    rid = str(resource_id) if resource_id is not None else None
    _insert(
        kind="audit",
        level=level,
        action=action,
        summary=summary,
        project_id=pid,
        actor_user_id=actor_user_id,
        resource_type=resource_type,
        resource_id=rid,
        outcome=outcome,
        detail=detail or {},
        request_id=request_id,
    )


def record_error(
    *,
    action: str,
    summary: str,
    detail: dict[str, Any] | None = None,
    project_id: UUID | str | None = None,
    actor_user_id: str | None = None,
    resource_type: str | None = None,
    resource_id: str | UUID | None = None,
    job_id: UUID | str | None = None,
    request_id: str | None = None,
    http_method: str | None = None,
    http_path: str | None = None,
    http_status: int | None = None,
    level: str = "error",
    exc: BaseException | None = None,
) -> None:
    d = dict(detail or {})
    if exc is not None:
        d.setdefault("type", type(exc).__name__)
        d.setdefault("message", str(exc)[:500])
        stack = "".join(traceback.format_exception(type(exc), exc, exc.__traceback__))
        d.setdefault("stack", stack[:6000])
    pid = UUID(str(project_id)) if project_id else None
    jid = UUID(str(job_id)) if job_id else None
    rid = str(resource_id) if resource_id is not None else None
    _insert(
        kind="error",
        level=level,
        action=action,
        summary=summary,
        project_id=pid,
        actor_user_id=actor_user_id,
        resource_type=resource_type,
        resource_id=rid,
        outcome="failed",
        detail=d,
        request_id=request_id,
        job_id=jid,
        http_method=http_method,
        http_path=http_path,
        http_status=http_status,
    )
