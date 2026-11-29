"""项目内目录树。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

_TABLE = (
    "素材库目录树，只整理库可见素材。"
    "主键：id。"
    "索引：project_id、parent_id；"
    "部分唯一索引 uq_folder_root_name(project_id, name) WHERE parent_id IS NULL；"
    "部分唯一索引 uq_folder_child_name(project_id, parent_id, name) WHERE parent_id IS NOT NULL。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "parent_id → folders.id ON DELETE CASCADE（自关联）；"
    "被 assets.folder_id 引用，ON DELETE SET NULL。"
)


class Folder(Base):
    __tablename__ = "folders"
    __table_args__ = (
        # PG 中 UNIQUE 对 NULL 不互斥；根目录与子目录分两条部分唯一索引
        Index(
            "uq_folder_root_name",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("parent_id IS NULL"),
        ),
        Index(
            "uq_folder_child_name",
            "project_id",
            "parent_id",
            "name",
            unique=True,
            postgresql_where=text("parent_id IS NOT NULL"),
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
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="外键 → projects.id，ON DELETE CASCADE；索引；两条部分唯一索引的前缀",
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("folders.id", ondelete="CASCADE"),
        nullable=True,
        index=True,
        comment="外键 → folders.id（父目录），ON DELETE CASCADE；根目录为空；索引",
    )
    name: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
        comment="目录名；同级唯一（根与子目录分别由部分唯一索引保证）",
    )
    path: Mapped[str] = mapped_column(
        String(2048), nullable=False, comment="面包屑路径，便于展示，非存储定位键"
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )

    children: Mapped[list[Folder]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
    )
    parent: Mapped[Folder | None] = relationship(
        back_populates="children",
        remote_side="Folder.id",
    )
