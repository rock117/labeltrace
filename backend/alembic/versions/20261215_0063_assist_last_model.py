"""dataset_assets：接受 AI 时记录模型 id/名称快照

Revision ID: 20261215_0063
Revises: 20261214_0062
Create Date: 2026-12-15
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261215_0063"
down_revision: Union[str, None] = "20261214_0062"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "dataset_assets",
        sa.Column(
            "assist_last_model_id",
            sa.String(length=128),
            nullable=True,
            comment=(
                "最近一次接受 AI 建议所用模型 id（assist_models.id 字符串）；"
                "与 assist_accepted_at 同写；拒绝不清除；无外键"
            ),
        ),
    )
    op.add_column(
        "dataset_assets",
        sa.Column(
            "assist_last_model_name",
            sa.String(length=256),
            nullable=True,
            comment=(
                "最近一次接受时的模型显示名快照（assist_models.display_name）；"
                "与 assist_accepted_at 同写；拒绝不清除；无外键"
            ),
        ),
    )
    op.execute(
        sa.text(
            "COMMENT ON TABLE dataset_assets IS "
            "'数据集成员，引用一张素材，可带划分与标注人。"
            "主键：(dataset_id, asset_id)。"
            "索引：asset_id、assignee_user_id；"
            "部分索引 ix_dataset_assets_assist_accepted(dataset_id) "
            "WHERE assist_accepted_at IS NOT NULL；"
            "唯一约束 uq_dataset_asset(dataset_id, asset_id) 与主键同列。"
            "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
            "asset_id → assets.id ON DELETE RESTRICT；"
            "assignee_user_id / assigned_by_user_id 逻辑对应 users.id 字符串，无外键；"
            "assist_accepted_at 为成员级「曾接受 AI」显式标记；"
            "assist_last_model_id / assist_last_model_name 为最近一次接受建议时的模型快照。"
            "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。'"
        )
    )
    # 存量：从（含软删）建议行回填最近 model_id，并尽量补显示名
    op.execute(
        sa.text(
            """
            UPDATE dataset_assets da
            SET
              assist_last_model_id = s.model_id,
              assist_last_model_name = COALESCE(am.display_name, NULLIF(s.model_id, ''))
            FROM (
              SELECT DISTINCT ON (dataset_id, asset_id)
                dataset_id, asset_id, model_id, updated_at
              FROM assist_suggestions
              WHERE model_id IS NOT NULL AND model_id <> ''
              ORDER BY dataset_id, asset_id, updated_at DESC
            ) s
            LEFT JOIN assist_models am
              ON am.id::text = s.model_id
            WHERE da.dataset_id = s.dataset_id
              AND da.asset_id = s.asset_id
              AND da.assist_accepted_at IS NOT NULL
              AND da.assist_last_model_id IS NULL
            """
        )
    )


def downgrade() -> None:
    op.drop_column("dataset_assets", "assist_last_model_name")
    op.drop_column("dataset_assets", "assist_last_model_id")
