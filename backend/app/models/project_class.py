"""项目类别词表。无顺序、无 YOLO 编号；数据集按引用顺序启用。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base

_TABLE = (
    "项目类别词表。稳定 id，无顺序、无 YOLO 编号。"
    "主键：id。"
    "索引：project_id；唯一约束 uq_project_class_name(project_id, name)。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 dataset_class_refs.class_id 引用，ON DELETE RESTRICT。"
)


class ProjectClass(Base):
    __tablename__ = "project_classes"
    __table_args__ = (
        UniqueConstraint("project_id", "name", name="uq_project_class_name"),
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
        ForeignKey("projects.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
        comment="外键 → projects.id，ON DELETE CASCADE；索引；唯一约束的一部分",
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
