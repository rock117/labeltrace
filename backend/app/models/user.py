"""平台用户（注册账号）。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, CheckConstraint, DateTime, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "平台注册账号。"
    "主键：id。"
    "索引：username 唯一；approval_status；is_disabled。"
    "is_platform_admin 无单独索引。"
    "约束：ck_users_approval_status 限定 approved、pending、rejected。"
    "关系：无数据库外键；memberships.user_id、dataset_assets.assignee_user_id "
    "以及各表 created_by / updated_by 以字符串保存 users.id。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
    "禁用：is_disabled 与审核/软删独立；为 true 时不可登录。"
)


class User(SoftDeleteMixin, Base):
    __tablename__ = "users"
    __table_args__ = (
        CheckConstraint(
            "approval_status IN ('approved', 'pending', 'rejected')",
            name="ck_users_approval_status",
        ),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    username: Mapped[str] = mapped_column(
        String(64), nullable=False, unique=True, comment="登录名；唯一索引"
    )
    password_hash: Mapped[str] = mapped_column(
        String(255), nullable=False, comment="口令哈希，不存明文"
    )
    is_platform_admin: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="平台超管，与项目角色无关；无单独索引",
    )
    approval_status: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="approved",
        server_default=text("'approved'"),
        index=True,
        comment="账号审核：approved 可用，pending 待审核，rejected 未通过；默认 approved；索引",
    )
    is_disabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        index=True,
        comment="是否禁用；与审核/软删独立；禁用后不可登录；索引",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="注册时间",
    )
