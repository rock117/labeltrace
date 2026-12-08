"""注册 / 登录。"""

from __future__ import annotations

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.approval import (
    APPROVED,
    PENDING,
    ensure_account_usable,
    registration_requires_approval,
)
from app.db.soft_delete import INCLUDE_DELETED
from app.auth.deps import CurrentUser, get_current_user
from app.auth.passwords import hash_password, verify_password
from app.auth.tokens import create_access_token
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.membership import Membership
from app.models.user import User

logger = get_logger("labeltrace.api.auth")

router = APIRouter(tags=["auth"])


class RegisterIn(BaseModel):
    username: str = Field(..., min_length=2, max_length=64)
    password: str = Field(..., min_length=6, max_length=128)


class LoginIn(BaseModel):
    username: str = Field(..., min_length=1, max_length=64)
    password: str = Field(..., min_length=1, max_length=128)


class UserOut(BaseModel):
    id: UUID
    username: str
    is_platform_admin: bool = False


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


class RegisterOut(BaseModel):
    approval_status: str
    access_token: str | None = None
    token_type: str = "bearer"
    user: UserOut | None = None


class RegistrationPolicyOut(BaseModel):
    registration_requires_approval: bool


def _normalize_username(raw: str) -> str:
    name = raw.strip()
    if not name:
        raise HTTPException(status_code=422, detail="用户名无效")
    if any(c.isspace() for c in name):
        raise HTTPException(status_code=422, detail="用户名不能包含空格")
    return name


@router.get("/auth/registration-policy", response_model=RegistrationPolicyOut)
def registration_policy(
    db: Annotated[Session, Depends(get_db)],
) -> RegistrationPolicyOut:
    return RegistrationPolicyOut(
        registration_requires_approval=registration_requires_approval(db)
    )


@router.post("/auth/register", response_model=RegisterOut, status_code=201)
def register(
    body: RegisterIn,
    db: Annotated[Session, Depends(get_db)],
) -> RegisterOut:
    username = _normalize_username(body.username)
    status = PENDING if registration_requires_approval(db) else APPROVED
    user = User(
        username=username,
        password_hash=hash_password(body.password),
        approval_status=status,
    )
    db.add(user)
    try:
        db.commit()
    except IntegrityError as exc:
        db.rollback()
        raise HTTPException(status_code=409, detail="用户名已存在") from exc
    db.refresh(user)
    logger.info(
        "user_registered user_id=%s username=%s approval_status=%s",
        user.id,
        user.username,
        user.approval_status,
    )
    profile = UserOut(
        id=user.id,
        username=user.username,
        is_platform_admin=bool(user.is_platform_admin),
    )
    if user.approval_status != APPROVED:
        return RegisterOut(approval_status=user.approval_status, user=profile)
    token = create_access_token(user_id=user.id, username=user.username)
    return RegisterOut(
        approval_status=APPROVED,
        access_token=token,
        user=profile,
    )


@router.post("/auth/login", response_model=TokenOut)
def login(
    body: LoginIn,
    db: Annotated[Session, Depends(get_db)],
) -> TokenOut:
    username = _normalize_username(body.username)
    # 含软删，便于返回「账号不可用」而非伪装成密码错误
    user = db.scalar(
        select(User)
        .where(User.username == username)
        .execution_options(**INCLUDE_DELETED)
    )
    if user is None or not verify_password(body.password, user.password_hash):
        raise HTTPException(status_code=401, detail="用户名或密码错误")
    ensure_account_usable(user)
    token = create_access_token(user_id=user.id, username=user.username)
    return TokenOut(
        access_token=token,
        user=UserOut(
            id=user.id,
            username=user.username,
            is_platform_admin=bool(user.is_platform_admin),
        ),
    )


@router.get("/auth/me", response_model=UserOut)
def me(user: Annotated[CurrentUser, Depends(get_current_user)]) -> UserOut:
    return UserOut(
        id=UUID(user.id),
        username=user.username,
        is_platform_admin=user.is_platform_admin,
    )


@router.get("/users", response_model=list[UserOut])
def search_users(
    _: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    q: str = Query("", max_length=64, description="用户名关键字（可空则按名字排序列出）"),
    limit: int = Query(20, ge=1, le=50),
    exclude_project_id: UUID | None = Query(
        None, description="排除已是该项目成员的用户"
    ),
) -> list[UserOut]:
    """登录用户可按用户名模糊搜索已通过审核的账号，便于邀请进项目。"""
    key = q.strip()
    stmt = select(User).where(
        User.approval_status == APPROVED,
        User.is_disabled.is_(False),
    )
    if key:
        stmt = stmt.where(User.username.ilike(f"%{key}%"))
    if exclude_project_id is not None:
        existing = {
            row
            for row in db.scalars(
                select(Membership.user_id).where(
                    Membership.project_id == exclude_project_id
                )
            ).all()
        }
        skip: set[UUID] = set()
        for raw in existing:
            try:
                skip.add(UUID(str(raw)))
            except ValueError:
                continue
        if skip:
            stmt = stmt.where(User.id.notin_(skip))
    rows = db.scalars(stmt.order_by(User.username.asc()).limit(limit)).all()
    return [UserOut(id=u.id, username=u.username) for u in rows]
