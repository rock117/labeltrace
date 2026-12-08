"""账号级站内通知。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_TABLE = (
    "账号级站内通知（任务终态等）；按 user_id 投递。"
    "主键：id。"
    "索引：(user_id, created_at)；部分索引 user_id WHERE read_at IS NULL。"
    "关系：user_id 逻辑对应用户 users.id（字符串），无数据库外键；"
    "ref.job_id / project_id 逻辑对应 jobs / projects，无数据库外键。"
    "无软删除。"
)


class Notification(Base):
    __tablename__ = "notifications"
    __table_args__ = (
        Index("ix_notifications_user_created", "user_id", "created_at"),
        Index(
            "ix_notifications_user_unread",
            "user_id",
            postgresql_where=text("read_at IS NULL"),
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
    user_id: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="接收人 users.id 字符串；索引；无数据库外键",
    )
    kind: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="通知类型，如 job.succeeded / job.failed / job.cancelled",
    )
    title: Mapped[str] = mapped_column(
        String(256), nullable=False, comment="标题"
    )
    body: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="摘要正文，可空"
    )
    ref: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="引用：job_id / project_id / job_type 等",
    )
    read_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="已读时间；空=未读；部分索引",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间；与 user_id 组成列表索引",
    )
