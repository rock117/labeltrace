"""项目：租户边界。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, String, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "项目，租户边界。"
    "主键：id。"
    "索引：无额外索引。"
    "关系：被 memberships、libraries、assets、tags、project_classes、datasets、"
    "frame_extract_jobs、dataset_imports、ingest_runs 以 project_id 引用，"
    "ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class Project(SoftDeleteMixin, Base):
    __tablename__ = "projects"
    __table_args__ = {"comment": _TABLE}
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    name: Mapped[str] = mapped_column(
        String(256), nullable=False, comment="项目名称"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )

    memberships: Mapped[list["Membership"]] = relationship(
        back_populates="project", cascade="all, delete-orphan"
    )


from app.models.membership import Membership as Membership  # noqa: E402, F401
