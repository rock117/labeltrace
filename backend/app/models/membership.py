"""项目成员与角色。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import TYPE_CHECKING, Any

from sqlalchemy import DateTime, ForeignKey, String, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.db.base import Base

if TYPE_CHECKING:
    from app.models.project import Project

_TABLE = (
    "项目成员。同一项目内一人一行，角色可多个，权限取并集。"
    "主键：id。"
    "索引：project_id、user_id；唯一约束 uq_membership_project_user(project_id, user_id)。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "user_id 逻辑对应 users.id 的字符串，无数据库外键。"
)


class Membership(Base):
    __tablename__ = "memberships"
    __table_args__ = (
        UniqueConstraint("project_id", "user_id", name="uq_membership_project_user"),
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
        comment="外键 → projects.id，ON DELETE CASCADE；索引；唯一约束的一部分",
    )
    user_id: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        index=True,
        comment="成员，存 users.id 字符串；索引；唯一约束的一部分；无数据库外键",
    )
    roles: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        comment="角色列表，如 owner / annotator / viewer；权限按并集计算",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="加入项目的时间",
    )

    project: Mapped[Project] = relationship(back_populates="memberships")


from app.models.project import Project as Project  # noqa: E402, F401
