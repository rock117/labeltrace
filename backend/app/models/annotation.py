"""按 (dataset, asset) 隔离的工作标注。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_TABLE = (
    "工作区标注，按数据集与素材隔离；发版时冻结进 dataset_versions.manifest。"
    "主键：id。"
    "索引：dataset_id、asset_id；唯一约束 uq_annotation_dataset_asset(dataset_id, asset_id)。"
    "关系：dataset_id → datasets.id ON DELETE CASCADE；"
    "asset_id → assets.id ON DELETE CASCADE。"
)


class Annotation(Base):
    __tablename__ = "annotations"
    __table_args__ = (
        UniqueConstraint(
            "dataset_id", "asset_id", name="uq_annotation_dataset_asset"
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
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="外键 → datasets.id，ON DELETE CASCADE；索引；唯一约束的一部分",
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="外键 → assets.id，ON DELETE CASCADE；索引；唯一约束的一部分",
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
        default="draft",
        comment="draft | in_review | ready；发版只认 ready",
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
