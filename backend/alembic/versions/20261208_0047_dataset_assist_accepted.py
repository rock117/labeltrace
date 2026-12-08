"""dataset_assets.assist_accepted_at：曾接受 AI 建议

Revision ID: 20261208_0047
Revises: 20261208_0046
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261208_0047"
down_revision: Union[str, None] = "20261208_0046"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = (
    "首次（或最近）接受 AI 建议的时间；非空表示曾接受；"
    "拒绝建议不清除；部分索引；非主键/外键"
)

_TABLE = (
    "数据集成员，引用一张素材，可带划分与标注人。"
    "主键：(dataset_id, asset_id)。"
    "索引：asset_id、assignee_user_id；"
    "部分索引 ix_dataset_assets_assist_accepted(dataset_id) WHERE assist_accepted_at IS NOT NULL；"
    "唯一约束 uq_dataset_asset(dataset_id, asset_id) 与主键同列。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT；"
    "assignee_user_id 逻辑对应 users.id 的字符串，无外键；"
    "assist_accepted_at 为成员级「曾接受 AI」显式标记，无外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "dataset_assets",
        sa.Column(
            "assist_accepted_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=_COL,
        ),
    )
    op.execute(
        sa.text(
            "CREATE INDEX IF NOT EXISTS ix_dataset_assets_assist_accepted "
            "ON dataset_assets (dataset_id) "
            "WHERE assist_accepted_at IS NOT NULL"
        )
    )
    op.execute(sa.text(f"COMMENT ON COLUMN dataset_assets.assist_accepted_at IS '{_COL}'"))
    op.execute(sa.text(f"COMMENT ON TABLE dataset_assets IS '{_TABLE}'"))


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_dataset_assets_assist_accepted"))
    op.drop_column("dataset_assets", "assist_accepted_at")
