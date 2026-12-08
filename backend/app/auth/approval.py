"""注册审核开关与账号状态。缺设置行时按「不审核」并记日志。"""

from __future__ import annotations

from fastapi import HTTPException
from sqlalchemy.orm import Session

from app.core.logging import get_logger
from app.models.system_setting import SystemSetting
from app.models.user import User

logger = get_logger("labeltrace.auth.approval")

SETTING_ID = 1
APPROVED = "approved"
PENDING = "pending"
REJECTED = "rejected"
STATUSES = frozenset({APPROVED, PENDING, REJECTED})

MSG_PENDING = "账号待管理员审核，通过后才能使用"
MSG_REJECTED = "账号未通过审核"
MSG_DISABLED = "账号已被禁用"
MSG_DELETED = "账号不可用"


def registration_requires_approval(db: Session) -> bool:
    row = db.get(SystemSetting, SETTING_ID)
    if row is None:
        # 迁移应插入 id=1。缺行时不拦注册，并留下日志。
        logger.warning("system_settings_missing id=%s; approval treated as off", SETTING_ID)
        return False
    return bool(row.registration_requires_approval)


def ensure_account_usable(user: User) -> None:
    """登录与鉴权：未软删 ∧ 已通过 ∧ 未禁用。"""
    if getattr(user, "is_deleted", 0) == 1:
        raise HTTPException(status_code=403, detail=MSG_DELETED)
    if getattr(user, "is_disabled", False):
        raise HTTPException(status_code=403, detail=MSG_DISABLED)
    if user.approval_status == APPROVED:
        return
    if user.approval_status == PENDING:
        raise HTTPException(status_code=403, detail=MSG_PENDING)
    raise HTTPException(status_code=403, detail=MSG_REJECTED)


def ensure_account_approved(user: User) -> None:
    """兼容旧调用名；等同 ensure_account_usable。"""
    ensure_account_usable(user)
