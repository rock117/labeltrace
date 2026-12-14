"""system_settings.jobs_config：任务类型并发上限

Revision ID: 20261214_0058
Revises: 20261214_0057
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0058"
down_revision: Union[str, None] = "20261214_0057"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = (
    "任务并发上限覆盖（JSON）；键如 assist_batch_max_running、"
    "model_train_max_running（正整数）。"
    "NULL/缺键表示默认 10；有值时按键覆盖。"
    "达上限的类型不再 claim 新的 pending，任务保持 pending（排队）"
)

_TABLE = (
    "平台级开关，全库一行（id 固定为 1）。"
    "主键：id。"
    "索引：is_deleted。无其它业务索引。"
    "约束：ck_system_settings_singleton 要求 id = 1。"
    "关系：无外键。"
    "jobs_config：按任务类型限制同时 running 数（JSON）。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "system_settings",
        sa.Column("jobs_config", sa.Text(), nullable=True, comment=_COL),
    )
    op.execute(sa.text(f"COMMENT ON COLUMN system_settings.jobs_config IS '{_COL}'"))
    op.execute(sa.text(f"COMMENT ON TABLE system_settings IS '{_TABLE}'"))


def downgrade() -> None:
    op.drop_column("system_settings", "jobs_config")
