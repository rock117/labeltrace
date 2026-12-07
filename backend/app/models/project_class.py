"""项目类别词表。无顺序、无 YOLO 编号；数据集按引用顺序启用。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, Index, String, func, text
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "项目类别词表。稳定 id，无顺序、无 YOLO 编号。"
    "主键：id。"
    "索引：project_id；部分唯一索引 uq_project_class_name(project_id, name) WHERE is_deleted = 0。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 dataset_class_refs.class_id 引用，ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class ProjectClass(SoftDeleteMixin, Base):
    __tablename__ = "project_classes"
    __table_args__ = (
        Index(
            "uq_project_class_name",
            "project_id",
            "name",
            unique=True,
            postgresql_where=text("is_deleted = 0"),
        ),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键。标注 shapes.classId 与版本 classes 冻结此 id",
    )
    project_id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("projects.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
        comment="外键 → projects.id，ON DELETE RESTRICT；索引；唯一约束的一部分",
    )
    name: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        comment="类别名称，项目内唯一；唯一约束的一部分",
    )
    color: Mapped[str | None] = mapped_column(
        String(32), nullable=True, comment="展示颜色，可空"
    )
    created_by: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="创建者 users.id 字符串；可空（历史行 / 导入兜底）；无数据库外键",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
