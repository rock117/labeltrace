"""assist_models catalog for AI annotate assist

Revision ID: 20261208_0041
Revises: 20261207_0040
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0041"
down_revision: Union[str, None] = "20261207_0040"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "平台级 AI 辅助模型目录：标注台可选用的 detect/segment 权重条目，与项目 ml_models 分离。"
    "主键：id。"
    "索引：slug 唯一；kind；enabled；"
    "部分唯一索引 uq_assist_models_kind_default(kind) WHERE is_default AND is_deleted = 0；"
    "无表间外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.create_table(
        "assist_models",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "slug",
            sa.String(64),
            nullable=False,
            comment="短名，全局唯一；索引（唯一约束）",
        ),
        sa.Column(
            "display_name",
            sa.String(128),
            nullable=False,
            comment="展示名（标注台/后台列表）",
        ),
        sa.Column(
            "kind",
            sa.String(16),
            nullable=False,
            comment="detect | segment；索引；默认唯一约束一部分",
        ),
        sa.Column(
            "weight_path",
            sa.Text(),
            nullable=False,
            comment=(
                "权重定位：绝对路径，或相对 ASSIST_WEIGHTS_DIR 的文件名/stem；"
                "detect 为 .pt/.onnx 文件；segment 为 SAM stem（配 .encoder/.decoder.onnx）"
            ),
        ),
        sa.Column(
            "weight_url",
            sa.Text(),
            nullable=True,
            comment="可选下载 URL（权重缺失时拉取）；可空",
        ),
        sa.Column(
            "enabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("true"),
            comment="是否启用；未启用不可被标注台选用；索引",
        ),
        sa.Column(
            "is_default",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="是否该 kind 默认项；同 kind 至多一条未删默认（部分唯一索引）",
        ),
        sa.Column(
            "sort_order",
            sa.Integer(),
            nullable=False,
            server_default=sa.text("0"),
            comment="列表排序，升序",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="创建时间",
        ),
        sa.Column(
            "updated_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="更新时间",
        ),
        sa.Column(
            "is_deleted",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("0"),
            comment="0 未删除，1 已删除；索引",
        ),
        sa.Column(
            "deleted_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="软删除时间，可空；恢复时清空",
        ),
        sa.Column(
            "deleted_by",
            sa.String(64),
            nullable=True,
            comment="软删除人，存 users.id 字符串；无数据库外键；恢复时清空",
        ),
        sa.UniqueConstraint("slug", name="uq_assist_models_slug"),
        comment=_TABLE,
    )
    op.create_index("ix_assist_models_kind", "assist_models", ["kind"])
    op.create_index("ix_assist_models_enabled", "assist_models", ["enabled"])
    op.create_index(
        "ix_assist_models_is_deleted", "assist_models", ["is_deleted"]
    )
    op.create_index(
        "uq_assist_models_kind_default",
        "assist_models",
        ["kind"],
        unique=True,
        postgresql_where=sa.text("is_default AND is_deleted = 0"),
    )
    op.execute(f"COMMENT ON TABLE assist_models IS '{_TABLE}'")


def downgrade() -> None:
    op.drop_table("assist_models")
