"""项目模型与标签的多对多。"""

from __future__ import annotations

import uuid

from sqlalchemy import ForeignKey, UniqueConstraint
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "项目模型与标签的关联。"
    "主键：(model_id, tag_id)。"
    "索引：tag_id；唯一约束 uq_ml_model_tag(model_id, tag_id) 与主键同列。"
    "关系：model_id → ml_models.id ON DELETE RESTRICT；"
    "tag_id → tags.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class MlModelTag(SoftDeleteMixin, Base):
    __tablename__ = "ml_model_tags"
    __table_args__ = (
        UniqueConstraint("model_id", "tag_id", name="uq_ml_model_tag"),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ml_models.id", ondelete="RESTRICT"),
        primary_key=True,
        comment="主键之一；外键 → ml_models.id，ON DELETE RESTRICT",
    )
    tag_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("tags.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
        comment="主键之一；外键 → tags.id，ON DELETE RESTRICT；索引",
    )
