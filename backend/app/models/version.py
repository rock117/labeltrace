"""不可变数据集版本。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "数据集版本。发版后只读；导出训练包绑本表，不绑工作区实时状态。"
    "主键：id。"
    "索引：dataset_id。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "parent_id → dataset_versions.id ON DELETE SET NULL（上一版本，自关联）。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class DatasetVersion(SoftDeleteMixin, Base):
    __tablename__ = "dataset_versions"
    __table_args__ = {"comment": _TABLE}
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
        comment="外键 → datasets.id，ON DELETE RESTRICT；索引",
    )
    name: Mapped[str] = mapped_column(String(256), nullable=False, comment="版本名称")
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dataset_versions.id", ondelete="SET NULL"),
        nullable=True,
        comment="外键 → dataset_versions.id（父版本），ON DELETE SET NULL；无单独索引",
    )
    classes: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        comment="发版时冻结的有序类别 [{id,name},…]",
    )
    enabled_annotation_types: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, comment="发版时冻结的启用标注类型"
    )
    manifest: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="冻结的成员、划分与每张图的 shapes",
    )
    member_sources: Mapped[list[Any]] = mapped_column(
        JSONB, nullable=False, default=list, comment="发版时的成员来源摘要"
    )
    change_summary: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True, comment="相对父版本的变更摘要，可空"
    )
    created_by: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="发版人，存 users.id 字符串，无外键"
    )
    note: Mapped[str | None] = mapped_column(Text, nullable=True, comment="版本说明，可空")
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="发版时间",
    )
