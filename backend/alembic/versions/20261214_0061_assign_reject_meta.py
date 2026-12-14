"""dataset_assets 指派元数据 + annotations.rejected_by

Revision ID: 20261214_0061
Revises: 20261214_0060
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0061"
down_revision: Union[str, None] = "20261214_0060"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "dataset_assets",
        sa.Column(
            "assigned_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=(
                "最近一次写入非空 assignee 的时间；清空分配时置空；"
                "待办「到达时间」依据；非主键/外键"
            ),
        ),
    )
    op.add_column(
        "dataset_assets",
        sa.Column(
            "assigned_by_user_id",
            sa.String(length=128),
            nullable=True,
            comment=(
                "最近一次指派人，存 users.id 字符串；清空分配时置空；无外键"
            ),
        ),
    )
    op.add_column(
        "annotations",
        sa.Column(
            "rejected_by",
            sa.String(length=128),
            nullable=True,
            comment=(
                "最近一次驳回人，存 users.id 字符串；与 rejected_at 同清同写；无外键"
            ),
        ),
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN dataset_assets.assignee_user_id IS "
            "'标注负责人，存 users.id 字符串；空表示未分配；索引；无外键'"
        )
    )


def downgrade() -> None:
    op.drop_column("annotations", "rejected_by")
    op.drop_column("dataset_assets", "assigned_by_user_id")
    op.drop_column("dataset_assets", "assigned_at")
