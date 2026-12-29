"""annotations：最近一次标注/通过时间；打回字段不再随交审清空

Revision ID: 20261226_0065
Revises: 20261226_0064
Create Date: 2026-12-26
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261226_0065"
down_revision: Union[str, None] = "20261226_0064"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "工作区标注，按数据集与素材隔离；发版时冻结进 dataset_versions.manifest。"
    "主键：id。"
    "索引：dataset_id、asset_id；部分唯一索引 uq_annotation_dataset_asset"
    "(dataset_id, asset_id) WHERE is_deleted = 0；"
    "部分索引 ix_annotations_rejected(dataset_id) WHERE status = 'rejected'。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "asset_id → assets.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_SHAPES = (
    "标注体：format + items[]；item 含 type / classId / 几何，"
    "以及稳定 id 与 origin（manual|assist|import）；"
    "origin=assist 时含 assistModelId / assistModelName 快照"
)

_REJECTED_AT = (
    "最近一次驳回时间；驳回时写入；"
    "再交审/通过后仍保留最近一次，当前是否待改只看 status；非主键/外键"
)
_REJECTED_BY = (
    "最近一次驳回人，存 users.id 字符串；与 rejected_at 同写；"
    "再交审/通过后仍保留；无外键"
)
_REJECT_REASON = (
    "最近一次驳回原因（可空）；驳回时可选填写；"
    "再交审/通过后仍保留最近一次；非主键/外键"
)
_ANNOTATED_AT = "最近一次交审或提交时间；缺则空，不得用 updated_at 顶替；非主键/外键"
_ANNOTATED_BY = (
    "最近一次交审或提交人，存 users.id 字符串；与 annotated_at 同写；无外键"
)
_APPROVED_AT = (
    "最近一次变为 ready 的时间；审核通过或关审核/负责人免自审提交时写入；"
    "交审进待审时不改；非主键/外键"
)
_APPROVED_BY = (
    "最近一次审核通过或直接就绪的操作人，存 users.id 字符串；与 approved_at 同写；无外键"
)


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"


def upgrade() -> None:
    op.add_column(
        "annotations",
        sa.Column(
            "annotated_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=_ANNOTATED_AT,
        ),
    )
    op.add_column(
        "annotations",
        sa.Column(
            "annotated_by",
            sa.String(length=128),
            nullable=True,
            comment=_ANNOTATED_BY,
        ),
    )
    op.add_column(
        "annotations",
        sa.Column(
            "approved_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment=_APPROVED_AT,
        ),
    )
    op.add_column(
        "annotations",
        sa.Column(
            "approved_by",
            sa.String(length=128),
            nullable=True,
            comment=_APPROVED_BY,
        ),
    )
    op.execute(
        sa.text(f"COMMENT ON TABLE annotations IS {_sql_literal(_TABLE)}")
    )
    op.execute(
        sa.text(
            f"COMMENT ON COLUMN annotations.shapes IS {_sql_literal(_SHAPES)}"
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN annotations.rejected_at IS "
            + _sql_literal(_REJECTED_AT)
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN annotations.rejected_by IS "
            + _sql_literal(_REJECTED_BY)
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN annotations.reject_reason IS "
            + _sql_literal(_REJECT_REASON)
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN annotations.annotated_at IS "
            + _sql_literal(_ANNOTATED_AT)
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN annotations.annotated_by IS "
            + _sql_literal(_ANNOTATED_BY)
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN annotations.approved_at IS "
            + _sql_literal(_APPROVED_AT)
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN annotations.approved_by IS "
            + _sql_literal(_APPROVED_BY)
        )
    )


def downgrade() -> None:
    op.drop_column("annotations", "approved_by")
    op.drop_column("annotations", "approved_at")
    op.drop_column("annotations", "annotated_by")
    op.drop_column("annotations", "annotated_at")
