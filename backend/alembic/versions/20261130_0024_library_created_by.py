"""libraries 增加 created_by。

Revision ID: 20261130_0024
Revises: 20261130_0023
Create Date: 2026-11-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261130_0024"
down_revision: Union[str, Sequence[str], None] = "20261130_0023"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "项目内可嵌套素材库，只整理库可见素材；顶层 parent_id 为空（非产品「根目录」）。"
    "主键：id。"
    "索引：project_id、parent_id；"
    "部分唯一索引 uq_library_root_name(project_id, name) WHERE parent_id IS NULL；"
    "部分唯一索引 uq_library_child_name(project_id, parent_id, name) WHERE parent_id IS NOT NULL。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "parent_id → libraries.id ON DELETE CASCADE（自关联）；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 assets.library_id 引用，ON DELETE SET NULL。"
)


def upgrade() -> None:
    op.add_column(
        "libraries",
        sa.Column("created_by", sa.String(64), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN libraries.created_by IS "
        "'创建者 users.id 字符串；可空（历史行）；无数据库外键'"
    )
    op.execute(f"COMMENT ON TABLE libraries IS '{_TABLE}'")


def downgrade() -> None:
    op.drop_column("libraries", "created_by")
