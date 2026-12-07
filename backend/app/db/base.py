"""SQLAlchemy Declarative Base，以及每张表都有的软删除列。"""

from datetime import datetime

from sqlalchemy import DateTime, SmallInteger, String, text
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


class SoftDeleteMixin:
    """is_deleted=0 表示前台可见。不是映射类，由各模型继承。"""

    is_deleted: Mapped[int] = mapped_column(
        SmallInteger,
        nullable=False,
        default=0,
        server_default=text("0"),
        index=True,
        comment="0 未删除，1 已删除；索引",
    )
    deleted_at: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
        comment="软删除时间，可空；恢复时清空",
    )
    deleted_by: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment="软删除人，存 users.id 字符串；无数据库外键；恢复时清空",
    )


class Base(DeclarativeBase):
    pass
