"""数据集工作区。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "数据集工作区：当前要标哪些图、启用哪些标注类型、是否开启标注审核。可改；发版另见 dataset_versions。"
    "主键：id。"
    "索引：project_id。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 dataset_class_refs、dataset_assets、dataset_tags、annotations、dataset_versions 引用，ON DELETE RESTRICT；"
    "被 dataset_imports.dataset_id、ingest_runs.dataset_id 引用，ON DELETE SET NULL。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class Dataset(SoftDeleteMixin, Base):
    __tablename__ = "datasets"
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
    name: Mapped[str] = mapped_column(String(256), nullable=False, comment="数据集名称")
    enabled_annotation_types: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=lambda: ["rect"],
        comment='启用的标注类型，如 ["rect"]',
    )
    review_mode: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="off",
        comment="off | on；off 交本张→ready，on→in_review 待 owner 通过",
    )
    created_by: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="创建者 users.id 字符串；可空（历史行）；无数据库外键",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
