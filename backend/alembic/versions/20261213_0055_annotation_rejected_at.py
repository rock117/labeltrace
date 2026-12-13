"""annotations.rejected_at：驳回待改标记

Revision ID: 20261213_0055
Revises: 20261212_0054
Create Date: 2026-12-13
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261213_0055"
down_revision: Union[str, None] = "20261212_0054"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = (
    "最近一次审核驳回时间；非空且 status=draft 表示驳回待改；"
    "交审/就绪/通过时清空；部分索引；非主键/外键"
)

_TABLE = (
    "工作区标注，按数据集与素材隔离；发版时冻结进 dataset_versions.manifest。"
    "主键：id。"
    "索引：dataset_id、asset_id；部分唯一索引 uq_annotation_dataset_asset(dataset_id, asset_id) WHERE is_deleted = 0；"
    "部分索引 ix_annotations_rejected(dataset_id) WHERE rejected_at IS NOT NULL。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "annotations",
        sa.Column(
            "rejected_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=_COL,
        ),
    )
    op.create_index(
        "ix_annotations_rejected",
        "annotations",
        ["dataset_id"],
        unique=False,
        postgresql_where=sa.text("rejected_at IS NOT NULL"),
    )
    op.execute(sa.text(f"COMMENT ON COLUMN annotations.rejected_at IS '{_COL}'"))
    op.execute(sa.text(f"COMMENT ON TABLE annotations IS '{_TABLE}'"))


def downgrade() -> None:
    op.drop_index("ix_annotations_rejected", table_name="annotations")
    op.drop_column("annotations", "rejected_at")
