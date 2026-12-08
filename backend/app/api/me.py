"""当前用户：通知、账户资料、改密。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, get_current_user, membership_roles
from app.auth.passwords import hash_password, verify_password
from app.core.errors import ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.membership import Membership
from app.models.notification import Notification
from app.models.project import Project
from app.models.user import User

router = APIRouter(prefix="/me", tags=["me"])
logger = get_logger("labeltrace.api.me")


class NotificationOut(BaseModel):
    id: UUID
    kind: str
    title: str
    body: str | None
    ref: dict[str, Any]
    read_at: datetime | None
    created_at: datetime

    model_config = {"from_attributes": True}


class NotificationsPage(BaseModel):
    items: list[NotificationOut]
    total: int
    limit: int
    offset: int


class UnreadCountOut(BaseModel):
    count: int


class AccountProjectOut(BaseModel):
    id: UUID
    name: str
    roles: list[str]


class AccountOut(BaseModel):
    id: UUID
    username: str
    is_platform_admin: bool
    created_at: datetime
    projects: list[AccountProjectOut]


class PasswordChangeIn(BaseModel):
    current_password: str = Field(..., min_length=1, max_length=128)
    new_password: str = Field(..., min_length=6, max_length=128)


def _notif_out(row: Notification) -> NotificationOut:
    return NotificationOut.model_validate(row)


@router.get("/notifications/unread-count", response_model=UnreadCountOut)
def unread_count(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> UnreadCountOut:
    n = db.scalar(
        select(func.count())
        .select_from(Notification)
        .where(
            Notification.user_id == user.id,
            Notification.read_at.is_(None),
        )
    )
    return UnreadCountOut(count=int(n or 0))


@router.get("/notifications", response_model=NotificationsPage)
def list_notifications(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    unread: Annotated[bool, Query()] = False,
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> NotificationsPage:
    q = select(Notification).where(Notification.user_id == user.id)
    count_q = (
        select(func.count())
        .select_from(Notification)
        .where(Notification.user_id == user.id)
    )
    if unread:
        q = q.where(Notification.read_at.is_(None))
        count_q = count_q.where(Notification.read_at.is_(None))
    total = int(db.scalar(count_q) or 0)
    rows = list(
        db.scalars(
            q.order_by(Notification.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return NotificationsPage(
        items=[_notif_out(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.post("/notifications/{notification_id}/read", response_model=NotificationOut)
def read_notification(
    notification_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> NotificationOut:
    row = db.get(Notification, notification_id)
    if row is None or row.user_id != user.id:
        raise NotFoundError("通知不存在")
    if row.read_at is None:
        row.read_at = datetime.now(timezone.utc)
        db.commit()
        db.refresh(row)
    return _notif_out(row)


@router.post("/notifications/read-all", response_model=UnreadCountOut)
def read_all_notifications(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> UnreadCountOut:
    now = datetime.now(timezone.utc)
    rows = list(
        db.scalars(
            select(Notification).where(
                Notification.user_id == user.id,
                Notification.read_at.is_(None),
            )
        ).all()
    )
    for row in rows:
        row.read_at = now
    db.commit()
    logger.info(
        "notifications_read_all user_id=%s n=%s",
        user.id,
        len(rows),
    )
    return UnreadCountOut(count=0)


@router.get("/account", response_model=AccountOut)
def get_account(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AccountOut:
    u = db.get(User, UUID(user.id))
    if u is None:
        raise NotFoundError("用户不存在")
    memberships = list(
        db.scalars(
            select(Membership).where(Membership.user_id == user.id)
        ).all()
    )
    projects: list[AccountProjectOut] = []
    order = ("owner", "annotator", "viewer")
    for m in memberships:
        p = db.get(Project, m.project_id)
        if p is None:
            continue
        roles = membership_roles(m)
        projects.append(
            AccountProjectOut(
                id=p.id,
                name=p.name,
                roles=[r for r in order if r in roles],
            )
        )
    projects.sort(key=lambda x: x.name.lower())
    return AccountOut(
        id=u.id,
        username=u.username,
        is_platform_admin=bool(u.is_platform_admin),
        created_at=u.created_at,
        projects=projects,
    )


@router.post("/password", status_code=204)
def change_password(
    body: PasswordChangeIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    u = db.get(User, UUID(user.id))
    if u is None:
        raise NotFoundError("用户不存在")
    if not verify_password(body.current_password, u.password_hash):
        raise ForbiddenError("当前密码不正确")
    if body.current_password == body.new_password:
        raise ValidationAppError("新密码不能与当前密码相同")
    u.password_hash = hash_password(body.new_password)
    db.commit()
    logger.info("password_changed user_id=%s", user.id)
