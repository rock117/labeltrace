"""视频分类时间段：同一时段可多标签，采样后加入数据集为 frame。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "数据集上对视频的分类时间段；每段至少一个类别（class_ids），"
    "同一时间区间上的多个整图类写在同一段，段与段的时间不得重叠。"
    "采样后产出 frame 加入数据集，并按 class_ids 各写一条 classification。"
    "主键：id。"
    "索引：dataset_id、video_asset_id、class_id、job_id、status。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "video_asset_id → assets.id ON DELETE RESTRICT；"
    "class_id → project_classes.id ON DELETE RESTRICT（与 class_ids 第一项同步）；"
    "class_ids 无外键，删除类别前由服务校验是否仍被任一段引用；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "assets.classify_segment_id 逻辑指向本表 id，无外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class VideoClassifySegment(SoftDeleteMixin, Base):
    __tablename__ = "video_classify_segments"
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
    video_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → assets.id（源视频），ON DELETE RESTRICT；索引",
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project_classes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → project_classes.id，ON DELETE RESTRICT；索引；与 class_ids 第一项同步",
    )
    class_ids: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        comment="本段全部类别 id（字符串 UUID），至少 1 个、去重保序；第一项等于 class_id。无外键。",
    )
    start_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="段起点毫秒（含）"
    )
    end_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="段终点毫秒（不含）；须 > start_ms"
    )
    frame_stride: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        comment="采样帧步长：段内每隔 N 帧取 1 帧；1=逐帧；无上限",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="draft",
        index=True,
        comment="draft | sampling | ready | failed；索引",
    )
    stats: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, comment="sampled_count 等"
    )
    error_message: Mapped[str | None] = mapped_column(
        String(2048), nullable=True, comment="失败原因"
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → jobs.id，ON DELETE SET NULL；索引",
    )
    created_by: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        comment="创建人 users.id 字符串；无外键",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
