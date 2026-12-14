"""按 (dataset, asset) 隔离的工作标注。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, String, Text, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "工作区标注，按数据集与素材隔离；发版时冻结进 dataset_versions.manifest。"
    "主键：id。"
    "索引：dataset_id、asset_id；部分唯一索引 uq_annotation_dataset_asset(dataset_id, asset_id) WHERE is_deleted = 0；"
    "部分索引 ix_annotations_rejected(dataset_id) WHERE status = 'rejected'。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class Annotation(SoftDeleteMixin, Base):
    __tablename__ = "annotations"
    __table_args__ = (
        Index(
            "uq_annotation_dataset_asset",
            "dataset_id",
            "asset_id",
            unique=True,
            postgresql_where=text("is_deleted = 0"),
        ),
        Index(
            "ix_annotations_rejected",
            "dataset_id",
            postgresql_where=text("status = 'rejected'"),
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
        comment="外键 → datasets.id，ON DELETE RESTRICT；索引；唯一约束的一部分",
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → assets.id，ON DELETE RESTRICT；索引；唯一约束的一部分",
    )
    shapes: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="标注体：format + items[]，item 含 type / classId / bbox",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="ready",
        comment=(
            "in_review=待审；rejected=驳回待改；ready=已就绪（唯一可发版）。"
            "已废弃 draft（迁移为 rejected 或 ready）；submitted 读作 ready。"
            "无记录=未处理。"
        ),
    )
    rejected_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment=(
            "最近一次驳回时间；status=rejected 时非空；"
            "交审/就绪/通过时清空；非主键/外键"
        ),
    )
    rejected_by: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment=(
            "最近一次驳回人，存 users.id 字符串；与 rejected_at 同清同写；无外键"
        ),
    )
    reject_reason: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment=(
            "最近一次驳回原因（可空）；status=rejected 时可选填写；"
            "交审/就绪/通过时清空；非主键/外键"
        ),
    )
    updated_by: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="最后修改人，存 users.id 字符串，无外键"
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
        comment="最后修改时间",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
