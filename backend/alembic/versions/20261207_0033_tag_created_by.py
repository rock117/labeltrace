"""tags.created_by

Revision ID: 20261207_0033
Revises: 20261206_0032
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0033"
down_revision: Union[str, None] = "20261206_0032"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "tags",
        sa.Column(
            "created_by",
            sa.String(length=64),
            nullable=True,
            comment="创建者 users.id 字符串；可空（历史行）；无数据库外键",
        ),
    )
    op.execute(
        "COMMENT ON COLUMN tags.created_by IS "
        "'创建者 users.id 字符串；可空（历史行）；无数据库外键'"
    )
    op.execute(
        "COMMENT ON TABLE tags IS "
        "'项目级扁平标签，用于跨目录筛选素材。"
        "主键：id。"
        "索引：project_id；唯一约束 uq_tag_project_name(project_id, name)。"
        "关系：project_id → projects.id ON DELETE CASCADE；"
        "created_by 逻辑对应用户 id（字符串），无数据库外键；"
        "被 asset_tags.tag_id 引用，ON DELETE CASCADE。'"
    )


def downgrade() -> None:
    op.drop_column("tags", "created_by")
