"""视频分类时间段：单标签，采样后入集为 frame。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_TABLE = (
    "数据集上对视频的分类时间段；每段恰好一个类别。"
    "采样后产出 frame 入集并写 classification。"
    "主键：id。"
    "索引：dataset_id、video_asset_id、class_id、job_id、status。"
    "关系：dataset_id → datasets.id ON DELETE CASCADE；"
    "video_asset_id → assets.id ON DELETE CASCADE；"
    "class_id → project_classes.id ON DELETE RESTRICT；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "assets.classify_segment_id 逻辑指向本表 id，无外键。"
)


class VideoClassifySegment(Base):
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
        ForeignKey("datasets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="外键 → datasets.id，ON DELETE CASCADE；索引",
    )
    video_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="外键 → assets.id（源视频），ON DELETE CASCADE；索引",
    )
    class_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("project_classes.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → project_classes.id，ON DELETE RESTRICT；段唯一类别；索引",
    )
    start_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="段起点毫秒（含）"
    )
    end_ms: Mapped[int] = mapped_column(
        Integer, nullable=False, comment="段终点毫秒（不含）；须 > start_ms"
    )
    interval_ms: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1000,
        comment="采样时间间隔毫秒",
    )
    max_frames: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="采样帧数上限；可空表示仅受间隔约束"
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
