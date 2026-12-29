"""项目级 ML 模型注册。"""

from __future__ import annotations

import uuid
from datetime import datetime
from typing import Any

from sqlalchemy import DateTime, ForeignKey, String, Text, func
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "项目级模型注册表：外部导入或训练产物。"
    "主键：id。"
    "索引：project_id、training_run_id、version_id。desc 无索引。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "version_id → dataset_versions.id ON DELETE SET NULL；"
    "training_run_id → training_runs.id ON DELETE SET NULL；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 ml_model_files.model_id、ml_model_tags.model_id 引用 ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class MlModel(SoftDeleteMixin, Base):
    __tablename__ = "ml_models"
    __table_args__ = {"comment": _TABLE}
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
        comment="外键 → projects.id，ON DELETE RESTRICT；索引",
    )
    name: Mapped[str] = mapped_column(
        String(256), nullable=False, comment="展示名称"
    )
    source: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        comment="import | training",
    )
    status: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="ready",
        comment="ready | failed",
    )
    framework: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="yolo",
        comment="框架标识，如 yolo",
    )
    format: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="pt",
        comment="权重格式，如 pt",
    )
    version_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("dataset_versions.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → dataset_versions.id，ON DELETE SET NULL；训练数据版本，可空",
    )
    training_run_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        ForeignKey("training_runs.id", ondelete="SET NULL"),
        nullable=True,
        index=True,
        comment="外键 → training_runs.id，ON DELETE SET NULL；source=training 时有值",
    )
    classes: Mapped[list[Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        comment="冻结类别 [{id,name},…]",
    )
    metrics: Mapped[dict[str, Any] | None] = mapped_column(
        JSONB, nullable=True, comment="指标快照，可空"
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True, comment="备注，可空；无索引")
    desc: Mapped[str | None] = mapped_column(
        "desc",
        Text,
        nullable=True,
        comment="模型说明，可空；无索引",
    )
    created_by: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="创建者 users.id 字符串；无数据库外键",
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
