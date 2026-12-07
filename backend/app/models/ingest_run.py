"""服务端硬链接入库记录（可重跑、可查询进度）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "服务端硬链接入库的一次运行，关页后仍可查进度。"
    "主键：id。"
    "索引：project_id、dataset_id、job_id、status。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "dataset_id → datasets.id ON DELETE SET NULL；"
    "job_id → jobs.id ON DELETE SET NULL。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class IngestRun(SoftDeleteMixin, Base):
    __tablename__ = "ingest_runs"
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
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → datasets.id，ON DELETE SET NULL；可选的目标数据集；索引",
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → jobs.id，ON DELETE SET NULL；索引",
    )
    media_root: Mapped[str | None] = mapped_column(
        String(2048), nullable=True, comment="容器内媒体根路径，可空"
    )
    yolo_root: Mapped[str | None] = mapped_column(
        String(2048), nullable=True, comment="容器内 YOLO 标注根路径，可空"
    )
    profile: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="detect | segment | obb | pose，可空"
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        index=True,
        comment="pending | running | succeeded | failed；索引",
    )
    stats: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, comment="入库统计"
    )
    error_message: Mapped[str | None] = mapped_column(
        Text, nullable=True, comment="失败原因"
    )
    created_by: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="创建人，存 users.id 字符串，无外键"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
        comment="最近状态变更时间",
    )
