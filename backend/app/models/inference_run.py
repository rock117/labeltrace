"""基于已登记模型的推测任务。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "一次模型推测任务；有展示名称，输入来源显式声明，结果在 prediction_items。"
    "主键：id。"
    "索引：project_id、model_id、job_id、status。name 无单独索引。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "model_id → ml_models.id ON DELETE RESTRICT；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 prediction_items.inference_run_id 引用 ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class InferenceRun(SoftDeleteMixin, Base):
    __tablename__ = "inference_runs"
    __table_args__ = {"comment": _TABLE}
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → projects.id，ON DELETE RESTRICT；索引",
    )
    model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ml_models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → ml_models.id，ON DELETE RESTRICT；索引",
    )
    name: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
        comment="本次推测的展示名称；无单独索引",
    )
    executor: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="mock",
        comment=(
            "冻结的推测 Provider id（列名历史原因；语义同 assist provider，"
            "如 mock|local|具名远程；禁止 http/external；创建时冻结）"
        ),
    )
    input_kind: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="library | dataset | assets",
    )
    input_ref: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="显式输入：library_id / dataset_id / asset_ids",
    )
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, comment="conf/iou 等"
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="queued",
        index=True,
        comment="queued | running | succeeded | failed | cancelled；索引",
    )
    progress: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True, comment="进度摘要，可空"
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="失败原因"
    )
    result_summary: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB,
        nullable=True,
        comment="如 processed/skipped 计数，可空",
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → jobs.id，ON DELETE SET NULL；索引",
    )
    created_by: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="创建者 users.id 字符串；无数据库外键",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
    finished_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="结束时间，可空",
    )
