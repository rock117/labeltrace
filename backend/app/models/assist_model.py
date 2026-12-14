"""平台级 AI 辅助模型目录（与项目 ml_models 分离）。"""

from __future__ import annotations

import uuid
from datetime import datetime

from sqlalchemy import Boolean, DateTime, Index, Integer, String, Text, UniqueConstraint, func, text
from sqlalchemy.dialects.postgresql import JSONB, UUID
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "平台级 AI 辅助模型目录：标注台可选用的 detect/segment 权重条目，与项目 ml_models 分离。"
    "主键：id。"
    "索引：slug 唯一；kind；enabled；source；ml_model_id；provider；"
    "部分唯一索引 uq_assist_models_kind_default(kind) WHERE is_default AND is_deleted = 0；"
    "关系：ml_model_id 逻辑对应 ml_models.id，无数据库外键；"
    "xal_type 为任务类型（local 推理路由权威字段，上传必填；无索引/外键）。"
    "provider 为推理集成身份（默认 local；远程为具名 id，可用 http_json 驱动）。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


class AssistModel(SoftDeleteMixin, Base):
    __tablename__ = "assist_models"
    __table_args__ = (
        UniqueConstraint("slug", name="uq_assist_models_slug"),
        Index(
            "uq_assist_models_kind_default",
            "kind",
            unique=True,
            postgresql_where=text("is_default AND is_deleted = 0"),
        ),
        Index("ix_assist_models_kind", "kind"),
        Index("ix_assist_models_enabled", "enabled"),
        Index("ix_assist_models_source", "source"),
        Index("ix_assist_models_ml_model_id", "ml_model_id"),
        Index("ix_assist_models_provider", "provider"),
        {"comment": _TABLE},
    )
    __doc__ = _TABLE

    id: Mapped[uuid.UUID] = mapped_column(
        UUID(as_uuid=True),
        primary_key=True,
        default=uuid.uuid4,
        comment="主键",
    )
    slug: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        comment="短名，全局唯一；索引（唯一约束）",
    )
    display_name: Mapped[str] = mapped_column(
        String(128),
        nullable=False,
        comment="展示名（标注台/后台列表）",
    )
    kind: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        comment="detect | segment；索引；默认唯一约束一部分",
    )
    weight_path: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        comment=(
            "权重定位：绝对路径，或相对 ASSIST_WEIGHTS_DIR 的文件名/stem；"
            "detect 为 .pt/.onnx 文件名；segment 为 SAM stem 或 *.encoder.onnx；"
            "upload 时 detect=原文件名，segment=*.encoder.onnx（decoder 同 Blob 目录约定）"
        ),
    )
    weight_url: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="可选下载 URL（权重缺失时拉取）；可空",
    )
    description: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment="模型说明，可空",
    )
    xal_type: Mapped[str | None] = mapped_column(
        String(64),
        nullable=True,
        comment=(
            "任务类型（推理路由权威字段）：如 yolo11 / yolo11_cls / yolo11_obb / "
            "yolo11_seg / rtdetr / segment_anything_2；上传与登记必须显式写入；"
            "禁止按文件名猜测；非主键/索引/外键"
        ),
    )
    source: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="upload",
        server_default=text("'upload'"),
        comment=(
            "权重/集成来源枚举（索引）："
            "upload | ml_model | preset | remote | external_runner；"
            "upload=后台上传；ml_model=项目模型库；preset=官方预设；"
            "remote=远程 HTTP（任意 base_url）；"
            "external_runner=外部 Runner（python_bin 起 sidecar，推理仍走 base_url）；"
            "已废弃 path，勿再写入"
        ),
    )
    storage_backend: Mapped[str | None] = mapped_column(
        String(32),
        nullable=True,
        comment="upload/ml_model 时 BlobStore backend；可空",
    )
    storage_key: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment=(
            "upload/ml_model 时 BlobStore key；可空；"
            "segment upload 存 encoder key，decoder 为同目录 *.decoder.onnx"
        ),
    )
    ml_model_id: Mapped[uuid.UUID | None] = mapped_column(
        UUID(as_uuid=True),
        nullable=True,
        comment="逻辑引用 ml_models.id；无数据库外键；可空；索引",
    )
    enabled: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
        comment="是否启用；未启用不可被标注台选用；索引",
    )
    is_default: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
        comment="是否该 kind 默认项；同 kind 至多一条未删默认（部分唯一索引）",
    )
    sort_order: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
        comment="列表排序，升序",
    )
    provider: Mapped[str] = mapped_column(
        String(64),
        nullable=False,
        default="local",
        server_default=text("'local'"),
        comment=(
            "推理集成身份（Provider id）：默认 local；远程为具名 id（勿用笼统 http）；"
            "索引"
        ),
    )
    provider_options: Mapped[dict | None] = mapped_column(
        JSONB,
        nullable=True,
        comment=(
            "Provider 配置 JSON：远程 HTTP 含 driver=http_json、base_url、"
            "timeout_s、api_key_env、remote_model_id；"
            "外部 Runner 含 python_bin、model_path、adapter、device、dtype、"
            "listen_port（系统写 base_url=http://127.0.0.1:listen_port，"
            "勿要求用户填 base_url；路径勿写死；密钥只写 ENV 名）；可空"
        ),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        nullable=False,
        comment="创建时间",
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        server_default=func.now(),
        onupdate=func.now(),
        nullable=False,
        comment="更新时间",
    )
