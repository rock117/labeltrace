"""后台任务状态表（亦为 PG 队列）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import Boolean, DateTime, Float, Integer, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "后台任务队列与状态；JOB_BACKEND=pg 时消费者按本表抢锁。"
    "主键：id。"
    "索引：job_type、status、lease_until、project_id。"
    "关系：frame_extract_jobs.job_id、dataset_imports.job_id、ingest_runs.job_id "
    "指向本表，ON DELETE SET NULL。"
    "project_id / created_by 为工作区归属（逻辑对应 projects / users，无数据库外键）；"
    "name 为任务显示名（入队默认类型中文名，可覆盖）；"
    "cancel_requested / pause_requested 供 running 协作取消/暂停；"
    "paused 需手动恢复，进程挂掉（租约过期）对可恢复类型落 paused 不自动续跑。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class Job(SoftDeleteMixin, Base):
    __tablename__ = "jobs"
    __table_args__ = {"comment": _TABLE}
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    job_type: Mapped[str] = mapped_column(
        String(64), nullable=False, index=True, comment="任务类型；索引"
    )
    name: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
        default="",
        server_default=text("''"),
        comment="任务显示名；入队默认类型中文名，可覆盖；非主键/外键/索引",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        index=True,
        comment=(
            "pending | running | paused | succeeded | failed | cancelled；索引。"
            "paused 可手动恢复续跑剩余；cancelled 为终态不可恢复"
        ),
    )
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, comment="入队参数"
    )
    progress: Mapped[float | None] = mapped_column(
        Float, nullable=True, comment="0–1 进度，可空"
    )
    result: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True, comment="成功时的结果摘要"
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="失败原因"
    )
    attempt: Mapped[int] = mapped_column(
        Integer, nullable=False, default=0, comment="已尝试次数"
    )
    locked_by: Mapped[str | None] = mapped_column(
        String(128), nullable=True, comment="当前持锁的 worker 标识"
    )
    lease_until: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        index=True,
        comment="租约到期时间；索引，供 SKIP LOCKED 抢任务",
    )
    project_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        index=True,
        comment="所属项目；工作区列表按此筛选；索引；无数据库外键",
    )
    created_by: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="发起人 users.id 字符串；无数据库外键",
    )
    cancel_requested: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="running 时协作取消请求；pending 取消直接写 status=cancelled",
    )
    pause_requested: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment=(
            "running 时协作暂停请求；handler 在条目间隙收尾为 paused；"
            "与 cancel_requested 互斥时优先取消"
        ),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="入队时间",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
        comment="最近状态变更时间",
    )
    started_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="开始执行时间"
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True, comment="结束时间"
    )
