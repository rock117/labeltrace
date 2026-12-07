"""平台超管：用户审核与注册开关。路径在 /api/v1/admin 下。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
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
        created_at=row.created_at,
    )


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
    approval_status: str = Query(PENDING),
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AdminUserPage:
    if approval_status not in STATUSES:
        raise ValidationAppError("审核状态无效")
    where = User.approval_status == approval_status
    total = db.scalar(select(func.count()).select_from(User).where(where)) or 0
    rows = db.scalars(
        select(User)
        .where(where)
        .order_by(User.created_at.desc())
        .limit(limit)
        .offset(offset)
    ).all()
    return AdminUserPage(
        items=[_user_out(row) for row in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


def _set_status(db: Session, actor: CurrentUser, user_id: UUID, status: str) -> None:
    row = db.get(User, user_id)
    if row is None:
        raise NotFoundError("用户不存在")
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
