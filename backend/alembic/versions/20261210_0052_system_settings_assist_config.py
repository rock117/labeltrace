"""system_settings.assist_config

Revision ID: 20261210_0052
Revises: 20261210_0051
Create Date: 2026-12-10
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261210_0052"
down_revision: Union[str, None] = "20261210_0051"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "system_settings",
        sa.Column(
            "assist_config",
            sa.Text(),
            nullable=True,
            comment=(
                "AI 辅助运维配置覆盖（JSON）；键如 assist_weights_dir、assist_ort_device 等。"
                "NULL 表示未配置，运维键回退 ASSIST_*；推理选型须模型目录；"
                "有值时按键覆盖对应环境变量"
            ),
        ),
    )
    op.execute(
        "COMMENT ON COLUMN system_settings.assist_config IS "
        "'AI 辅助运维配置覆盖（JSON）；键如 assist_weights_dir、assist_ort_device 等。"
        "NULL 表示未配置，运维键回退 ASSIST_*；推理选型须模型目录；"
        "有值时按键覆盖对应环境变量'"
    )


def downgrade() -> None:
    op.drop_column("system_settings", "assist_config")
