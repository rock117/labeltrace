"""项目内可嵌套素材库树。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "项目内可嵌套素材库，只整理库可见素材；顶层 parent_id 为空（非产品「根目录」）。"
    "主键：id。"
    "索引：project_id、parent_id；"
    "部分唯一索引 uq_library_root_name(project_id, name) WHERE parent_id IS NULL AND is_deleted = 0；"
    "部分唯一索引 uq_library_child_name(project_id, parent_id, name) WHERE parent_id IS NOT NULL AND is_deleted = 0。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "parent_id → libraries.id ON DELETE RESTRICT（自关联）；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 assets.library_id 引用（ON DELETE SET NULL）；"
    "被 library_assets.library_id 引用（ON DELETE RESTRICT，多库挂载）。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class Library(SoftDeleteMixin, Base):
    __tablename__ = "libraries"
    __table_args__ = (
        # PG 中 UNIQUE 对 NULL 不互斥；顶层与子库分两条部分唯一索引
        Index(
            "uq_library_root_name",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("parent_id IS NULL AND is_deleted = 0"),
        ),
        Index(
            "uq_library_child_name",
            "project_id",
            "parent_id",
            "name",
            unique=True,
            postgresql_where=text("parent_id IS NOT NULL AND is_deleted = 0"),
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
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → projects.id，ON DELETE RESTRICT；索引；两条部分唯一索引的前缀",
    )
    parent_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("libraries.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
        comment="外键 → libraries.id（父素材库），ON DELETE RESTRICT；顶层为空；索引",
    )
    name: Mapped[str] = mapped_column(
        String(256),
        nullable=False,
        comment="素材库名；同级唯一（顶层与子库分别由部分唯一索引保证）",
    )
    path: Mapped[str] = mapped_column(
        String(2048), nullable=False, comment="面包屑路径，便于展示，非存储定位键"
    )
    created_by: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="创建者 users.id 字符串；可空（历史行）；无数据库外键",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )

    children: Mapped[list[Library]] = relationship(
        back_populates="parent",
        cascade="all, delete-orphan",
    )
    parent: Mapped[Library | None] = relationship(
        back_populates="children",
        remote_side="Library.id",
    )
