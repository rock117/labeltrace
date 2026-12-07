"""平台级开关。全库一行。"""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, SmallInteger, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "平台级开关，全库一行（id 固定为 1）。"
    "主键：id。"
    "索引：is_deleted。无其它业务索引。"
    "约束：ck_system_settings_singleton 要求 id = 1。"
    "关系：无外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class SystemSetting(SoftDeleteMixin, Base):
    __tablename__ = "system_settings"
    __table_args__ = (
        CheckConstraint("id = 1", name="ck_system_settings_singleton"),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    id: Mapped[int] = mapped_column(
        SmallInteger,
        primary_key=True,
        comment="主键，固定为 1",
    )
    registration_requires_approval: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="为真时新注册用户为 pending，须超管通过后才能登录；为假时注册即为 approved",
    )
