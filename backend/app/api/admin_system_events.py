"""平台超管：系统日志（操作审计 + 关键错误）列表与硬删除。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import delete, func, or_, select
from sqlalchemy.orm import Session

from app.api.admin import require_platform_admin
from app.auth.deps import CurrentUser
from app.core.errors import NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.system_event import SystemEvent
from app.services.entity_labels import project_names, user_usernames

router = APIRouter(prefix="/admin/system-events", tags=["admin-system-events"])
logger = get_logger("labeltrace.api.admin_system_events")


class SystemEventOut(BaseModel):
    id: UUID
    occurred_at: datetime
    kind: str
    level: str
    actor_user_id: str | None
    actor_username: str | None = None
    project_id: UUID | None
    project_name: str | None = None
    action: str
    resource_type: str | None
    resource_id: str | None
    outcome: str | None
    request_id: str | None
    job_id: UUID | None
    http_method: str | None
    http_path: str | None
    http_status: int | None
    summary: str
    detail: dict[str, Any] | None = None

    model_config = {"from_attributes": True}


class SystemEventsPage(BaseModel):
    items: list[SystemEventOut]
    total: int
    limit: int
    offset: int


def _out(
    row: SystemEvent,
    *,
    actor_username: str | None = None,
    project_name: str | None = None,
    include_detail: bool = False,
) -> SystemEventOut:
    return SystemEventOut(
        id=row.id,
        occurred_at=row.occurred_at,
        kind=row.kind,
        level=row.level,
        actor_user_id=row.actor_user_id,
        actor_username=actor_username,
        project_id=row.project_id,
        project_name=project_name,
        action=row.action,
        resource_type=row.resource_type,
        resource_id=row.resource_id,
        outcome=row.outcome,
        request_id=row.request_id,
        job_id=row.job_id,
        http_method=row.http_method,
        http_path=row.http_path,
        http_status=row.http_status,
        summary=row.summary,
        detail=dict(row.detail or {}) if include_detail else None,
    )


@router.get("", response_model=SystemEventsPage)
def list_system_events(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    kind: Annotated[Literal["audit", "error"] | None, Query()] = None,
    action: Annotated[str | None, Query()] = None,
    actor: Annotated[str | None, Query(description="用户 id 或用户名片段")] = None,
    project: Annotated[
        str | None, Query(description="项目名称片段（模糊匹配）")
    ] = None,
    project_id: Annotated[
        UUID | None, Query(description="精确项目 id（可选，优先于 project）")
    ] = None,
    request_id: Annotated[str | None, Query()] = None,
    q: Annotated[str | None, Query(description="summary / action 模糊")] = None,
    from_time: Annotated[datetime | None, Query(alias="from")] = None,
    to_time: Annotated[datetime | None, Query(alias="to")] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> SystemEventsPage:
    base = select(SystemEvent)
    count_q = select(func.count()).select_from(SystemEvent)

    if kind:
        base = base.where(SystemEvent.kind == kind)
        count_q = count_q.where(SystemEvent.kind == kind)
    if action:
        a = action.strip()
        if a:
            base = base.where(SystemEvent.action == a)
            count_q = count_q.where(SystemEvent.action == a)
    if project_id is not None:
        base = base.where(SystemEvent.project_id == project_id)
        count_q = count_q.where(SystemEvent.project_id == project_id)
    elif project and project.strip():
        from app.models.project import Project

        pids = list(
            db.scalars(
                select(Project.id).where(
                    Project.name.ilike(f"%{project.strip()}%")
                )
            ).all()
        )
        if not pids:
            return SystemEventsPage(items=[], total=0, limit=limit, offset=offset)
        base = base.where(SystemEvent.project_id.in_(pids))
        count_q = count_q.where(SystemEvent.project_id.in_(pids))
    if request_id:
        rid = request_id.strip()
        if rid:
            base = base.where(SystemEvent.request_id == rid)
            count_q = count_q.where(SystemEvent.request_id == rid)
    if from_time is not None:
        base = base.where(SystemEvent.occurred_at >= from_time)
        count_q = count_q.where(SystemEvent.occurred_at >= from_time)
    if to_time is not None:
        base = base.where(SystemEvent.occurred_at <= to_time)
        count_q = count_q.where(SystemEvent.occurred_at <= to_time)
    if q:
        needle = f"%{q.strip()}%"
        if q.strip():
            clause = or_(
                SystemEvent.summary.ilike(needle),
                SystemEvent.action.ilike(needle),
            )
            base = base.where(clause)
            count_q = count_q.where(clause)
    if actor:
        a = actor.strip()
        if a:
            # 精确 id，或用户名命中后的 id 集合
            from app.models.user import User

            uid_hits = list(
                db.scalars(
                    select(User.id).where(User.username.ilike(f"%{a}%"))
                ).all()
            )
            uid_strs = [str(u) for u in uid_hits]
            if a in uid_strs or len(a) >= 8:
                uid_strs.append(a)
            if uid_strs:
                base = base.where(SystemEvent.actor_user_id.in_(uid_strs))
                count_q = count_q.where(SystemEvent.actor_user_id.in_(uid_strs))
            else:
                base = base.where(SystemEvent.actor_user_id == a)
                count_q = count_q.where(SystemEvent.actor_user_id == a)

    total = int(db.scalar(count_q) or 0)
    rows = list(
        db.scalars(
            base.order_by(SystemEvent.occurred_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    pmap = project_names(db, {r.project_id for r in rows if r.project_id})
    umap = user_usernames(db, {r.actor_user_id for r in rows if r.actor_user_id})
    return SystemEventsPage(
        items=[
            _out(
                r,
                actor_username=umap.get(r.actor_user_id or ""),
                project_name=pmap.get(str(r.project_id)) if r.project_id else None,
                include_detail=True,
            )
            for r in rows
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


class HardDeleteIn(BaseModel):
    """硬删：传 ids，或传 before（可选 kind）按时间范围清理。二者择一。"""

    ids: list[UUID] | None = Field(default=None, max_length=500)
    before: datetime | None = Field(
        default=None, description="删除 occurred_at 早于该时刻的事件"
    )
    kind: Literal["audit", "error"] | None = None


class HardDeleteOut(BaseModel):
    deleted: int


@router.post("/hard-delete", response_model=HardDeleteOut)
def hard_delete_system_events(
    body: HardDeleteIn,
    user: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> HardDeleteOut:
    has_ids = bool(body.ids)
    has_before = body.before is not None
    if has_ids == has_before:
        raise ValidationAppError("请只提供 ids 或 before 之一")
    if has_ids:
        assert body.ids is not None
        uniq = list(dict.fromkeys(body.ids))
        result = db.execute(
            delete(SystemEvent).where(SystemEvent.id.in_(uniq))
        )
        deleted = int(result.rowcount or 0)
        db.commit()
        logger.info(
            "system_events_hard_delete_ids count=%s actor=%s",
            deleted,
            user.id,
        )
        from app.services.system_events import record_audit

        record_audit(
            action="admin.system_event.hard_delete",
            summary=f"硬删除系统事件 {deleted} 条（按 id）",
            actor_user_id=user.id,
            resource_type="system_event",
            detail={"mode": "ids", "requested": len(uniq), "deleted": deleted},
        )
        return HardDeleteOut(deleted=deleted)

    assert body.before is not None
    stmt = delete(SystemEvent).where(SystemEvent.occurred_at < body.before)
    if body.kind:
        stmt = stmt.where(SystemEvent.kind == body.kind)
    result = db.execute(stmt)
    deleted = int(result.rowcount or 0)
    db.commit()
    logger.info(
        "system_events_hard_delete_before count=%s before=%s kind=%s actor=%s",
        deleted,
        body.before.isoformat(),
        body.kind,
        user.id,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="admin.system_event.hard_delete",
        summary=f"硬删除系统事件 {deleted} 条（早于 {body.before.isoformat()}）",
        actor_user_id=user.id,
        resource_type="system_event",
        detail={
            "mode": "before",
            "before": body.before.isoformat(),
            "kind": body.kind,
            "deleted": deleted,
        },
    )
    return HardDeleteOut(deleted=deleted)


@router.delete("/{event_id}", status_code=204)
def hard_delete_one_system_event(
    event_id: UUID,
    user: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = db.get(SystemEvent, event_id)
    if row is None:
        raise NotFoundError("系统事件不存在")
    summary_snip = (row.summary or "")[:80]
    kind = row.kind
    action = row.action
    db.delete(row)
    db.commit()
    logger.info(
        "system_event_hard_delete id=%s kind=%s action=%s actor=%s",
        event_id,
        kind,
        action,
        user.id,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="admin.system_event.hard_delete",
        summary=f"硬删除系统事件「{summary_snip}」",
        actor_user_id=user.id,
        resource_type="system_event",
        resource_id=event_id,
        detail={"kind": kind, "action": action},
    )


@router.get("/{event_id}", response_model=SystemEventOut)
def get_system_event(
    event_id: UUID,
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SystemEventOut:
    row = db.get(SystemEvent, event_id)
    if row is None:
        raise NotFoundError("系统事件不存在")
    pmap = project_names(db, {row.project_id} if row.project_id else set())
    umap = user_usernames(
        db, {row.actor_user_id} if row.actor_user_id else set()
    )
    return _out(
        row,
        actor_username=umap.get(row.actor_user_id or ""),
        project_name=pmap.get(str(row.project_id)) if row.project_id else None,
        include_detail=True,
    )
