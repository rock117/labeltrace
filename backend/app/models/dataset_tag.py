"""数据集与标签的多对多。"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "数据集与标签的关联。"
    "主键：(dataset_id, tag_id)。"
    "索引：tag_id；唯一约束 uq_dataset_tag(dataset_id, tag_id) 与主键同列。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "tag_id → tags.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class DatasetTag(SoftDeleteMixin, Base):
    __tablename__ = "dataset_tags"
    __table_args__ = (
        UniqueConstraint("dataset_id", "tag_id", name="uq_dataset_tag"),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        primary_key=True,
        comment="主键之一；外键 → datasets.id，ON DELETE RESTRICT",
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tags.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
        comment="主键之一；外键 → tags.id，ON DELETE RESTRICT；索引",
    )
