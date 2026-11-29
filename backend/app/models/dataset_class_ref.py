"""数据集按顺序启用的项目类别。名字与颜色在 project_classes。"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, Integer, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_TABLE = (
    "数据集按顺序启用的项目类别。名称与颜色在 project_classes。"
    "主键：(dataset_id, class_id)。"
    "索引：主键即索引；唯一约束 uq_dataset_class_ref_idx(dataset_id, idx)。"
    "关系：dataset_id → datasets.id ON DELETE CASCADE；"
    "class_id → project_classes.id ON DELETE RESTRICT。"
)


class DatasetClassRef(Base):
    __tablename__ = "dataset_class_refs"
    __table_args__ = (
        UniqueConstraint("dataset_id", "idx", name="uq_dataset_class_ref_idx"),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="CASCADE"),
        primary_key=True,
        comment="主键之一；外键 → datasets.id，ON DELETE CASCADE；唯一约束的一部分",
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project_classes.id", ondelete="RESTRICT"),
        primary_key=True,
        comment="主键之一；外键 → project_classes.id，ON DELETE RESTRICT",
    )
    idx: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        comment="在本数据集中的顺序，从 0 起；导出 YOLO 时映射为类别编号；唯一约束的一部分",
    )
