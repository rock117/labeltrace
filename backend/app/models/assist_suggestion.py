"""标注台 AI 辅助建议（未采纳前不进工作区标注）。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "标注台 AI 辅助建议：本图/点选/批量预标产物，显式接受后才写入 annotations。"
    "主键：id。"
    "索引：dataset_id、asset_id、job_id、source；"
    "部分唯一索引 uq_assist_suggestions_dataset_asset(dataset_id, asset_id) WHERE is_deleted = 0。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT；"
    "job_id → jobs.id ON DELETE SET NULL（批量任务，可空）。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class AssistSuggestion(SoftDeleteMixin, Base):
    __tablename__ = "assist_suggestions"
    __table_args__ = (
        Index(
            "uq_assist_suggestions_dataset_asset",
            "dataset_id",
            "asset_id",
            unique=True,
            postgresql_where=text("is_deleted = 0"),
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
    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → datasets.id，ON DELETE RESTRICT；索引；唯一约束一部分",
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → assets.id，ON DELETE RESTRICT；索引；唯一约束一部分",
    )
    source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        index=True,
        comment="来源：click | image | batch；索引",
    )
    items: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        comment="建议项列表：type/bbox|points/score/labelHint/classId?",
    )
    model_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        default="",
        comment="所用辅助模型配置 id（非 ml_models 表）",
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → jobs.id，ON DELETE SET NULL；批量任务可空；索引",
    )
    created_by: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="创建人 users.id 字符串；无数据库外键",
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
        comment="更新时间",
    )
