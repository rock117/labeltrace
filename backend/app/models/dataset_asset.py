"""数据集成员：对素材的引用。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, UniqueConstraint, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "数据集成员，引用一张素材，可带划分与标注人。"
    "主键：(dataset_id, asset_id)。"
    "索引：asset_id、assignee_user_id；"
    "部分索引 ix_dataset_assets_assist_accepted(dataset_id) WHERE assist_accepted_at IS NOT NULL；"
    "唯一约束 uq_dataset_asset(dataset_id, asset_id) 与主键同列。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT；"
    "assignee_user_id / assigned_by_user_id 逻辑对应 users.id 字符串，无外键；"
    "assist_accepted_at 为成员级「曾接受 AI」显式标记，无外键；"
    "assist_last_model_id / assist_last_model_name 为最近一次接受建议时的模型快照"
    "（id 逻辑对应 assist_models.id；name 为当时 display_name，无外键）。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class DatasetAsset(SoftDeleteMixin, Base):
    __tablename__ = "dataset_assets"
    __table_args__ = (
        UniqueConstraint("dataset_id", "asset_id", name="uq_dataset_asset"),
        Index(
            "ix_dataset_assets_assist_accepted",
            "dataset_id",
            postgresql_where=text("assist_accepted_at IS NOT NULL"),
        ),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    dataset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="RESTRICT"),
        primary_key=True,
        comment="主键之一；外键 → datasets.id，ON DELETE RESTRICT",
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        primary_key=True,
        index=True,
        comment="主键之一；外键 → assets.id，ON DELETE RESTRICT；索引",
    )
    split: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unassigned",
        comment="train | val | test | unassigned；P0 发版时再按比例划分",
    )
    assignee_user_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        index=True,
        comment="标注负责人，存 users.id 字符串；空表示未分配；索引；无外键",
    )
    assigned_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment=(
            "最近一次写入非空 assignee 的时间；清空分配时置空；"
            "待办「到达时间」依据；非主键/外键"
        ),
    )
    assigned_by_user_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment=(
            "最近一次指派人，存 users.id 字符串；清空分配时置空；无外键"
        ),
    )
    assist_accepted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment=(
            "首次（或最近）接受 AI 建议的时间；非空表示曾接受；"
            "拒绝建议不清除；部分索引；非主键/外键"
        ),
    )
    assist_last_model_id: Mapped[str | None] = mapped_column(
        String(128),
        nullable=True,
        comment=(
            "最近一次接受 AI 建议所用模型 id（assist_models.id 字符串）；"
            "与 assist_accepted_at 同写；拒绝不清除；无外键"
        ),
    )
    assist_last_model_name: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        comment=(
            "最近一次接受时的模型显示名快照（assist_models.display_name）；"
            "与 assist_accepted_at 同写；拒绝不清除；无外键"
        ),
    )
