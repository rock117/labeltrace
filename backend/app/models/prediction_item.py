"""推测结果：单张素材上的预测。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Index, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "推测 Run 下单张素材的预测结果（只读，不写工作区标注）。"
    "主键：id。"
    "索引：inference_run_id、asset_id；"
    "部分唯一索引 uq_prediction_run_asset(inference_run_id, asset_id) WHERE is_deleted = 0。"
    "关系：inference_run_id → inference_runs.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class PredictionItem(SoftDeleteMixin, Base):
    __tablename__ = "prediction_items"
    __table_args__ = (
        Index(
            "uq_prediction_run_asset",
            "inference_run_id",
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
    inference_run_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("inference_runs.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → inference_runs.id，ON DELETE RESTRICT；索引；唯一约束一部分",
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → assets.id，ON DELETE RESTRICT；索引；唯一约束一部分",
    )
    shapes: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        comment="预测 shapes（含 type/classId/geometry/score?）",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="写入时间",
    )
