"""YOLO 数据集导入记录。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "一次 YOLO 包导入的记录与进度。"
    "主键：id。"
    "索引：project_id、dataset_id、job_id、status。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "dataset_id → datasets.id ON DELETE SET NULL；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "assets.import_id 逻辑指向本表 id，无外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class DatasetImport(SoftDeleteMixin, Base):
    __tablename__ = "dataset_imports"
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
    dataset_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("datasets.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → datasets.id，ON DELETE SET NULL；导入目标数据集；索引",
    )
    job_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("jobs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → jobs.id，ON DELETE SET NULL；索引",
    )
    package_name: Mapped[str] = mapped_column(
        String(512), nullable=False, comment="上传包文件名"
    )
    storage_backend: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="包文件所在 BlobStore 后端，可空"
    )
    storage_key: Mapped[str | None] = mapped_column(
        String(512), nullable=True, comment="包文件对象键，可空"
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pending",
        index=True,
        comment="pending | running | succeeded | failed；索引",
    )
    stats: Mapped[dict[str, Any]] = mapped_column(
        JSONB, nullable=False, default=dict, comment="导入统计，含 profile"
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
