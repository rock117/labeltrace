"""模型附属文件（权重等）。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import BigInteger, DateTime, ForeignKey, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "模型文件（权重/日志等），二进制在 BlobStore。"
    "主键：id。"
    "索引：model_id。"
    "关系：model_id → ml_models.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class MlModelFile(SoftDeleteMixin, Base):
    __tablename__ = "ml_model_files"
    __table_args__ = {"comment": _TABLE}
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    model_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("ml_models.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → ml_models.id，ON DELETE RESTRICT；索引",
    )
    kind: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="weights",
        comment="weights | log | other",
    )
    filename: Mapped[str] = mapped_column(
        String(512), nullable=False, comment="下载展示文件名"
    )
    storage_backend: Mapped[str] = mapped_column(
        String(32), nullable=False, comment="BlobStore backend id"
    )
    storage_key: Mapped[str] = mapped_column(
        String(1024), nullable=False, comment="BlobStore key"
    )
    size_bytes: Mapped[int] = mapped_column(
        BigInteger, nullable=False, default=0, comment="字节数"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
