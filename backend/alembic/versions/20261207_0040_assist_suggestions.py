"""assist_suggestions for AI annotate assist

Revision ID: 20261207_0040
Revises: 20261207_0039
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261207_0040"
down_revision: Union[str, None] = "20261207_0039"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "标注台 AI 辅助建议：本图/点选/批量预标产物，显式接受后才写入 annotations。"
    "主键：id。"
    "索引：dataset_id、asset_id、job_id、source；"
    "部分唯一索引 uq_assist_suggestions_dataset_asset(dataset_id, asset_id) WHERE is_deleted = 0。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT；"
    "job_id → jobs.id ON DELETE SET NULL（批量任务，可空）。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.create_table(
        "assist_suggestions",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="RESTRICT"),
            nullable=False,
            comment="外键 → datasets.id，ON DELETE RESTRICT；索引；唯一约束一部分",
        ),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("assets.id", ondelete="RESTRICT"),
            nullable=False,
            comment="外键 → assets.id，ON DELETE RESTRICT；索引；唯一约束一部分",
        ),
        sa.Column(
            "source",
            sa.String(32),
            nullable=False,
            comment="来源：click | image | batch；索引",
        ),
        sa.Column(
            "items",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment="建议项列表：type/bbox|points/score/labelHint/classId?",
        ),
        sa.Column(
            "model_id",
            sa.String(128),
            nullable=False,
            server_default="",
            comment="所用辅助模型配置 id（非 ml_models 表）",
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="SET NULL"),
            nullable=True,
            comment="外键 → jobs.id，ON DELETE SET NULL；批量任务可空；索引",
        ),
        sa.Column(
            "created_by",
            sa.String(64),
            nullable=False,
            comment="创建人 users.id 字符串；无数据库外键",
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
        comment=_TABLE,
    )
    op.create_index(
        "ix_assist_suggestions_dataset_id", "assist_suggestions", ["dataset_id"]
    )
    op.create_index(
        "ix_assist_suggestions_asset_id", "assist_suggestions", ["asset_id"]
    )
    op.create_index(
        "ix_assist_suggestions_source", "assist_suggestions", ["source"]
    )
    op.create_index(
        "ix_assist_suggestions_job_id", "assist_suggestions", ["job_id"]
    )
    op.create_index(
        "ix_assist_suggestions_is_deleted", "assist_suggestions", ["is_deleted"]
    )
    op.create_index(
        "uq_assist_suggestions_dataset_asset",
        "assist_suggestions",
        ["dataset_id", "asset_id"],
        unique=True,
        postgresql_where=sa.text("is_deleted = 0"),
    )
    op.execute(f"COMMENT ON TABLE assist_suggestions IS '{_TABLE}'")


def downgrade() -> None:
    op.drop_table("assist_suggestions")
