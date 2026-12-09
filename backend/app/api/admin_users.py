"""平台超管：用户审核、禁用/启用、软删/恢复与注册开关。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.api.admin import require_platform_admin
from app.auth.approval import APPROVED, PENDING, REJECTED, STATUSES
from app.auth.deps import CurrentUser
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.db.soft_delete import INCLUDE_DELETED, mark_deleted, restore_deleted
from app.models.system_setting import SystemSetting
from app.models.user import User

logger = get_logger("labeltrace.api.admin_users")

router = APIRouter(prefix="/admin", tags=["admin"])


class SettingsOut(BaseModel):
    registration_requires_approval: bool


class SettingsIn(BaseModel):
    registration_requires_approval: bool


class AdminUserOut(BaseModel):
    id: UUID
    username: str
    approval_status: str
    is_platform_admin: bool
    is_disabled: bool
    is_deleted: int
    created_at: datetime


class AdminUserPage(BaseModel):
    items: list[AdminUserOut]
    total: int
    limit: int
    offset: int


def _settings_row(db: Session) -> SystemSetting:
    row = db.get(SystemSetting, 1)
    if row is None:
        raise NotFoundError("系统设置不存在")
    return row


def _user_out(row: User) -> AdminUserOut:
    return AdminUserOut(
        id=row.id,
        username=row.username,
        approval_status=row.approval_status,
        is_platform_admin=bool(row.is_platform_admin),
        is_disabled=bool(row.is_disabled),
        is_deleted=int(row.is_deleted or 0),
        created_at=row.created_at,
    )


def _load_user(db: Session, user_id: UUID) -> User:
    row = db.get(User, user_id, execution_options=INCLUDE_DELETED)
    if row is None:
        raise NotFoundError("用户不存在")
    return row


def _forbid_self(actor: CurrentUser, row: User, action: str) -> None:
    if str(row.id) == actor.id:
        raise ConflictError(f"不能{action}自己的账号")


@router.get("/settings", response_model=SettingsOut)
def get_settings(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SettingsOut:
    row = _settings_row(db)
    return SettingsOut(
        registration_requires_approval=bool(row.registration_requires_approval)
    )


@router.put("/settings", response_model=SettingsOut)
def put_settings(
    body: SettingsIn,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> SettingsOut:
    row = _settings_row(db)
    row.registration_requires_approval = body.registration_requires_approval
    db.commit()
    logger.info(
        "registration_requires_approval value=%s actor=%s",
        row.registration_requires_approval,
        actor.id,
    )
    return SettingsOut(
        registration_requires_approval=bool(row.registration_requires_approval)
    )


@router.get("/users", response_model=AdminUserPage)
def list_users(
    _: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
    approval_status: str | None = Query(None),
    is_disabled: bool | None = Query(None),
    is_deleted: int = Query(0, ge=0, le=1),
    q: str = Query("", max_length=64),
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AdminUserPage:
    if approval_status is not None and approval_status not in STATUSES:
        raise ValidationAppError("审核状态无效")
    stmt = (
        select(User)
        .execution_options(**INCLUDE_DELETED)
        .where(User.is_deleted == is_deleted)
    )
    count_stmt = (
        select(func.count())
        .select_from(User)
        .execution_options(**INCLUDE_DELETED)
        .where(User.is_deleted == is_deleted)
    )
    if approval_status is not None:
        stmt = stmt.where(User.approval_status == approval_status)
        count_stmt = count_stmt.where(User.approval_status == approval_status)
    if is_disabled is not None:
        stmt = stmt.where(User.is_disabled.is_(is_disabled))
        count_stmt = count_stmt.where(User.is_disabled.is_(is_disabled))
    key = q.strip()
    if key:
        stmt = stmt.where(User.username.ilike(f"%{key}%"))
        count_stmt = count_stmt.where(User.username.ilike(f"%{key}%"))
    total = db.scalar(count_stmt) or 0
    rows = db.scalars(
        stmt.order_by(User.created_at.desc()).limit(limit).offset(offset)
    ).all()
    return AdminUserPage(
        items=[_user_out(row) for row in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


def _set_status(db: Session, actor: CurrentUser, user_id: UUID, status: str) -> None:
    row = _load_user(db, user_id)
    if status == REJECTED and str(row.id) == actor.id:
        raise ConflictError("不能拒绝自己的账号")
    if status == REJECTED and row.is_platform_admin:
        raise ConflictError("不能拒绝平台超管")
    if row.approval_status != status:
        row.approval_status = status
        db.commit()
        logger.info(
            "user_approval user_id=%s status=%s actor=%s",
            row.id,
            status,
            actor.id,
        )


@router.post("/users/{user_id}/approve", status_code=204)
def approve_user(
    user_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    _set_status(db, actor, user_id, APPROVED)


@router.post("/users/{user_id}/reject", status_code=204)
def reject_user(
    user_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    _set_status(db, actor, user_id, REJECTED)


@router.post("/users/{user_id}/disable", status_code=204)
def disable_user(
    user_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load_user(db, user_id)
    _forbid_self(actor, row, "禁用")
    if not row.is_disabled:
        row.is_disabled = True
        db.commit()
        logger.info("user_disabled user_id=%s actor=%s", row.id, actor.id)
        from app.services.system_events import record_audit

        record_audit(
            action="admin.user.disable",
            summary=f"禁用用户「{row.username}」",
            actor_user_id=actor.id,
            resource_type="user",
            resource_id=row.id,
            detail={"username": row.username},
        )


@router.post("/users/{user_id}/enable", status_code=204)
def enable_user(
    user_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load_user(db, user_id)
    _forbid_self(actor, row, "启用")
    if row.is_disabled:
        row.is_disabled = False
        db.commit()
        logger.info("user_enabled user_id=%s actor=%s", row.id, actor.id)


@router.post("/users/{user_id}/soft-delete", status_code=204)
def soft_delete_user(
    user_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load_user(db, user_id)
    _forbid_self(actor, row, "软删除")
    if row.is_deleted == 1:
        return
    mark_deleted(row, actor.id)
    db.commit()
    logger.info("user_soft_deleted user_id=%s actor=%s", row.id, actor.id)
    from app.services.system_events import record_audit

    record_audit(
        action="admin.user.soft_delete",
        summary=f"软删除用户「{row.username}」",
        actor_user_id=actor.id,
        resource_type="user",
        resource_id=row.id,
        detail={"username": row.username},
    )


@router.post("/users/{user_id}/restore", status_code=204)
def restore_user(
    user_id: UUID,
    actor: Annotated[CurrentUser, Depends(require_platform_admin)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    row = _load_user(db, user_id)
    if row.is_deleted != 1:
        raise ValidationAppError("该用户未软删除")
    # username 唯一，软删后同名未删行不应存在（唯一约束含已删则需检查）
    clash = db.scalar(
        select(User).where(
            User.username == row.username,
            User.id != row.id,
            User.is_deleted == 0,
        )
    )
    if clash is not None:
        raise ConflictError("同名未删除账号已存在，无法恢复")
    restore_deleted(row)
    db.commit()
    logger.info("user_restored user_id=%s actor=%s", row.id, actor.id)
