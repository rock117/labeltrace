"""素材库 ↔ 库可见素材的多对多挂载（同一 Asset 可出现在多个素材库）。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, PrimaryKeyConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "素材库与库可见素材的挂载关系：同一 image/video 可出现在多个素材库，"
    "Blob 仍按 content_hash 只存一份（local / MinIO 均适用）。"
    "主键：(library_id, asset_id)。"
    "索引：无额外索引（主键即覆盖双向查找）。"
    "关系：library_id → libraries.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class LibraryAsset(SoftDeleteMixin, Base):
    __tablename__ = "library_assets"
    __table_args__ = (
        PrimaryKeyConstraint("library_id", "asset_id", name="pk_library_assets"),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    library_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("libraries.id", ondelete="RESTRICT"),
        nullable=False,
        comment="主键之一；外键 → libraries.id，ON DELETE RESTRICT",
    )
    asset_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("assets.id", ondelete="RESTRICT"),
        nullable=False,
        comment="主键之一；外键 → assets.id，ON DELETE RESTRICT",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="挂入该素材库的时间",
    )
