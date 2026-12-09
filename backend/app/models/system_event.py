"""系统事件：操作审计与关键错误（管理端系统日志）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, Index, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_TABLE = (
    "系统事件（操作审计 + 关键错误），供管理端「系统日志」查询。"
    "主键：id。"
    "索引：occurred_at；(kind, occurred_at)；(actor_user_id, occurred_at)；"
    "(project_id, occurred_at)；(action, occurred_at)；request_id。"
    "关系：actor_user_id / project_id / job_id / resource_id 均为逻辑引用，无数据库外键。"
    "无软删除；过期行可物理清理。"
)


class SystemEvent(Base):
    __tablename__ = "system_events"
    __table_args__ = (
        Index("ix_system_events_kind_occurred", "kind", "occurred_at"),
        Index("ix_system_events_actor_occurred", "actor_user_id", "occurred_at"),
        Index("ix_system_events_project_occurred", "project_id", "occurred_at"),
        Index("ix_system_events_action_occurred", "action", "occurred_at"),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True), primary_key=True, default=uuid.uuid4, comment="主键"
    )
    occurred_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        index=True,
        comment="发生时间；索引；列表默认降序",
    )
    kind: Mapped[str] = mapped_column(
        String(16), nullable=False, comment="audit | error；与 occurred_at 组成索引"
    )
    level: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="info",
        comment="info | warning | error",
    )
    actor_user_id: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="操作者 users.id；可空（系统）；索引前缀；无数据库外键",
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="项目 id；可空；索引前缀；无数据库外键",
    )
    action: Mapped[str] = mapped_column(
        String(96),
        nullable=False,
        comment="稳定点分码，如 dataset.create / http.500 / job.failed；索引前缀",
    )
    resource_type: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="主资源类型，如 dataset / library / job"
    )
    resource_id: Mapped[str | None] = mapped_column(
        String(64), nullable=True, comment="主资源 id 字符串；无数据库外键"
    )
    outcome: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="succeeded | failed | denied；可空"
    )
    request_id: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        index=True,
        comment="请求 id；串 D11 日志；索引",
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="关联 jobs.id；可空；无数据库外键",
    )
    http_method: Mapped[str | None] = mapped_column(
        String(16), nullable=True, comment="HTTP 方法；可空"
    )
    http_path: Mapped[str | None] = mapped_column(
        String(512), nullable=True, comment="HTTP 路径；可空"
    )
    http_status: Mapped[int | None] = mapped_column(
        nullable=True, comment="HTTP 状态码；可空"
    )
    summary: Mapped[str] = mapped_column(
        String(512), nullable=False, comment="列表主文案；人可读短句"
    )
    detail: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="追因 JSON；禁密码/token；堆栈须截断",
    )
