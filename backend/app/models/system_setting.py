"""平台级开关。全库一行。"""

from __future__ import annotations

from sqlalchemy import Boolean, CheckConstraint, SmallInteger, Text, text
from sqlalchemy.orm import Mapped, mapped_column

from app.db.base import Base, SoftDeleteMixin

_TABLE = (
    "平台级开关，全库一行（id 固定为 1）。"
    "主键：id。"
    "索引：is_deleted。无其它业务索引。"
    "约束：ck_system_settings_singleton 要求 id = 1。"
    "关系：无外键。"
    "jobs_config：按任务类型限制同时 running 数（JSON）。"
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
    ingest_allow_roots: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment=(
            "服务器入库白名单根目录；多个用 ; 分隔。"
            "非空（含空字符串）时覆盖环境变量 INGEST_ALLOW_ROOTS；"
            "NULL 表示未在库中配置，回退环境变量"
        ),
    )
    assist_config: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment=(
            "AI 辅助运维配置覆盖（JSON）；键如 assist_weights_dir、assist_ort_device 等。"
            "NULL 表示未配置，运维键回退 ASSIST_* 环境变量；有值时按键覆盖。"
            "标注台推理选型不走本字段冷启动兜底，须后台模型目录启用项"
        ),
    )
    jobs_config: Mapped[str | None] = mapped_column(
        Text,
        nullable=True,
        comment=(
            "任务并发上限覆盖（JSON）；键如 assist_batch_max_running、"
            "model_train_max_running（正整数）。"
            "NULL/缺键表示默认 10；有值时按键覆盖。"
            "达上限的类型不再 claim 新的 pending，任务保持 pending（排队）"
        ),
    )
