"""annotations：draft→rejected/ready；reject_reason；驳回索引

Revision ID: 20261214_0062
Revises: 20261214_0061
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0062"
down_revision: Union[str, None] = "20261214_0061"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "annotations",
        sa.Column(
            "reject_reason",
            sa.Text(),
            nullable=True,
            comment=(
                "最近一次驳回原因（可空）；status=rejected 时可选填写；"
                "交审/就绪/通过时清空；非主键/外键"
            ),
        ),
    )
    # draft + 有驳回标记 → rejected；其余 draft → ready
    op.execute(
        sa.text(
            """
            UPDATE annotations
            SET status = 'rejected'
            WHERE status = 'draft' AND rejected_at IS NOT NULL
            """
        )
    )
    op.execute(
        sa.text(
            """
            UPDATE annotations
            SET status = 'ready'
            WHERE status = 'draft'
            """
        )
    )
    op.execute(
        sa.text(
            """
            COMMENT ON COLUMN annotations.status IS
            'in_review=待审；rejected=驳回待改；ready=已就绪（唯一可发版）。'
            '已废弃 draft；submitted 读作 ready。无记录=未处理。'
            """
        )
    )
    op.execute(sa.text("DROP INDEX IF EXISTS ix_annotations_rejected"))
    op.create_index(
        "ix_annotations_rejected",
        "annotations",
        ["dataset_id"],
        postgresql_where=sa.text("status = 'rejected'"),
    )
    op.execute(
        sa.text(
            """
            COMMENT ON TABLE annotations IS
            '工作区标注，按数据集与素材隔离；发版时冻结进 dataset_versions.manifest。'
            '主键：id。'
            '索引：dataset_id、asset_id；部分唯一索引 uq_annotation_dataset_asset'
            '(dataset_id, asset_id) WHERE is_deleted = 0；'
            '部分索引 ix_annotations_rejected(dataset_id) WHERE status = ''rejected''。'
            '关系：dataset_id → datasets.id ON DELETE RESTRICT；'
            'asset_id → assets.id ON DELETE RESTRICT。'
            '软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。'
            """
        )
    )


def downgrade() -> None:
    op.execute(sa.text("DROP INDEX IF EXISTS ix_annotations_rejected"))
    op.create_index(
        "ix_annotations_rejected",
        "annotations",
        ["dataset_id"],
        postgresql_where=sa.text("rejected_at IS NOT NULL"),
    )
    op.execute(
        sa.text(
            """
            UPDATE annotations
            SET status = 'draft'
            WHERE status = 'rejected'
            """
        )
    )
    op.drop_column("annotations", "reject_reason")
