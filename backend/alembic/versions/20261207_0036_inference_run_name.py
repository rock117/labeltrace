"""inference_runs.name

Revision ID: 20261207_0036
Revises: 20261207_0035
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0036"
down_revision: Union[str, None] = "20261207_0035"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "一次模型推测任务；有展示名称，输入来源显式声明，结果在 prediction_items。"
    "主键：id。"
    "索引：project_id、model_id、job_id、status。name 无单独索引。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "model_id → ml_models.id ON DELETE CASCADE；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 prediction_items.inference_run_id 引用 ON DELETE CASCADE。"
)


def upgrade() -> None:
    op.add_column(
        "inference_runs",
        sa.Column("name", sa.String(length=256), nullable=True),
    )
    op.execute(
        "UPDATE inference_runs SET name = '未命名推测' WHERE name IS NULL OR name = ''"
    )
    op.alter_column("inference_runs", "name", nullable=False)
    op.execute(
        "COMMENT ON COLUMN inference_runs.name IS "
        "'本次推测的展示名称；无单独索引'"
    )
    op.execute(f"COMMENT ON TABLE inference_runs IS '{_TABLE}'")


def downgrade() -> None:
    op.drop_column("inference_runs", "name")
