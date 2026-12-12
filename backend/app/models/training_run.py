"""基于数据集版本的训练实验。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "数据集版本上的一次训练实验；成功后可登记 ml_models。"
    "主键：id。"
    "索引：project_id、version_id、job_id、status。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "version_id → dataset_versions.id ON DELETE RESTRICT；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 ml_models.training_run_id 引用 ON DELETE SET NULL。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class TrainingRun(SoftDeleteMixin, Base):
    __tablename__ = "training_runs"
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
    version_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dataset_versions.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → dataset_versions.id，ON DELETE RESTRICT；索引",
    )
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → datasets.id，ON DELETE RESTRICT；冗余便于列表；索引",
    )
    executor: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="mock",
        comment=(
            "冻结的训练 Provider id（列名历史原因；语义同 assist provider，"
            "如 mock|local|具名远程；禁止 http/external；创建时冻结）"
        ),
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="queued",
        index=True,
        comment="queued | running | succeeded | failed | cancelled；索引",
    )
    config: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, comment="超参等配置快照"
    )
    progress: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True, comment="进度摘要，可空"
    )
    metrics: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True, comment="成功后的指标，可空"
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="失败原因"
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
