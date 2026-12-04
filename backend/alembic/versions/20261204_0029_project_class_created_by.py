"""project_classes 增加 created_by。

Revision ID: 20261204_0029
Revises: 20261203_0028
Create Date: 2026-12-04
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261204_0029"
down_revision: Union[str, Sequence[str], None] = "20261203_0028"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "项目类别词表。稳定 id，无顺序、无 YOLO 编号。"
    "主键：id。"
    "索引：project_id；唯一约束 uq_project_class_name(project_id, name)。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 dataset_class_refs.class_id 引用，ON DELETE RESTRICT。"
)


def upgrade() -> None:
    op.add_column(
        "project_classes",
        sa.Column("created_by", sa.String(64), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN project_classes.created_by IS "
        "'创建者 users.id 字符串；可空（历史行 / 导入兜底）；无数据库外键'"
    )
    op.execute(f"COMMENT ON TABLE project_classes IS '{_TABLE}'")


def downgrade() -> None:
    op.drop_column("project_classes", "created_by")
