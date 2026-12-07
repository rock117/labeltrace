"""ml_models.desc

Revision ID: 20261207_0039
Revises: 20261207_0038
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0039"
down_revision: Union[str, None] = "20261207_0038"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "项目级模型注册表：外部导入或训练产物。"
    "主键：id。"
    "索引：project_id、training_run_id、version_id。desc 无索引。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "version_id → dataset_versions.id ON DELETE SET NULL；"
    "training_run_id → training_runs.id ON DELETE SET NULL；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 ml_model_files.model_id 引用 ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "ml_models",
        sa.Column("desc", sa.Text(), nullable=True, comment="模型说明，可空；无索引"),
    )
    op.execute(
        'COMMENT ON COLUMN ml_models."desc" IS \'模型说明，可空；无索引\''
    )
    op.execute("COMMENT ON TABLE ml_models IS " + "'" + _TABLE.replace("'", "''") + "'")
    op.execute(
        "COMMENT ON COLUMN ml_models.notes IS '备注，可空；无索引'"
    )


def downgrade() -> None:
    op.drop_column("ml_models", "desc")
