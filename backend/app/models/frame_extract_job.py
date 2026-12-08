"""抽帧任务记录。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, Integer, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "一次抽帧设置与进度。产出的 frame 挂在 assets，不进目录平铺。"
    "主键：id。"
    "索引：project_id、video_asset_id、job_id、status。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "video_asset_id → assets.id ON DELETE RESTRICT；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "assets.extract_job_id 逻辑指向本表 id，无外键；"
    "name 为任务显示名（可改），无外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class FrameExtractJob(SoftDeleteMixin, Base):
    __tablename__ = "frame_extract_jobs"
    __table_args__ = {"comment": _TABLE}
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → projects.id，ON DELETE RESTRICT；索引",
    )
    video_asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → assets.id（源视频），ON DELETE RESTRICT；索引",
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → jobs.id，ON DELETE SET NULL；索引用以轮询通用任务",
    )
    name: Mapped[str | None] = mapped_column(
        String(256),
        nullable=True,
        comment="任务显示名；可改；空则 UI 回退视频名+参数；非主键/外键/索引",
    )
    mode: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="stride_frames | interval_ms"
    )
    stride: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="每隔 N 帧；mode=stride_frames 时使用"
    )
    interval_ms: Mapped[int | None] = mapped_column(
        Integer, nullable=True, comment="每隔 T 毫秒；mode=interval_ms 时使用"
    )
    options: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, comment="起止范围、max_frames 等"
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        index=True,
        comment="pending | running | succeeded | failed；索引",
    )
    stats: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        comment="extracted_count、kept_count、discarded_count 等",
    )
    error_message: Mapped[str | None] = mapped_column(
        String(2048), nullable=True, comment="失败原因"
    )
    created_by: Mapped[str] = mapped_column(
        String(128), nullable=False, comment="创建人，存 users.id 字符串，无外键"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
