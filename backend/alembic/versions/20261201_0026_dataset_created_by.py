"""datasets 增加 created_by。

Revision ID: 20261201_0026
Revises: 20261201_0025
Create Date: 2026-12-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261201_0026"
down_revision: Union[str, Sequence[str], None] = "20261201_0025"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "数据集工作区：当前要标哪些图、启用哪些标注类型。可改；发版另见 dataset_versions。"
    "主键：id。"
    "索引：project_id。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 dataset_class_refs、dataset_assets、annotations、dataset_versions 引用，ON DELETE CASCADE；"
    "被 dataset_imports.dataset_id、ingest_runs.dataset_id 引用，ON DELETE SET NULL。"
)


def upgrade() -> None:
    op.add_column(
        "datasets",
        sa.Column("created_by", sa.String(64), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN datasets.created_by IS "
        "'创建者 users.id 字符串；可空（历史行）；无数据库外键'"
    )
    op.execute(f"COMMENT ON TABLE datasets IS '{_TABLE}'")


def downgrade() -> None:
    op.drop_column("datasets", "created_by")
