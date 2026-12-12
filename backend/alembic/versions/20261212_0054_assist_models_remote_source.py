"""assist_models.source：废弃 path，合法值为 upload|ml_model|preset|remote

Revision ID: 20261212_0054
Revises: 20261212_0053
Create Date: 2026-12-12
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261212_0054"
down_revision: Union[str, None] = "20261212_0053"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SOURCE_COMMENT = (
    "权重/集成来源枚举（索引）：upload | ml_model | preset | remote；"
    "upload=后台上传；ml_model=项目模型库；preset=官方预设；"
    "remote=远程 HTTP（provider≠local）；已废弃 path，勿再写入"
)


def upgrade() -> None:
    # 远程误写 path → remote
    op.execute(
        sa.text(
            """
            UPDATE assist_models
            SET source = 'remote'
            WHERE COALESCE(provider, 'local') <> 'local'
              AND COALESCE(source, 'path') IN ('path', '')
            """
        )
    )
    # 本机遗留 path → upload（进入目录可见；权重仍按 weight_path/storage 解析）
    op.execute(
        sa.text(
            """
            UPDATE assist_models
            SET source = 'upload'
            WHERE COALESCE(provider, 'local') = 'local'
              AND COALESCE(source, 'path') IN ('path', '')
            """
        )
    )
    op.alter_column(
        "assist_models",
        "source",
        server_default=sa.text("'upload'"),
        existing_type=sa.String(length=16),
        existing_nullable=False,
    )
    op.execute(
        sa.text(
            f"COMMENT ON COLUMN assist_models.source IS '{_SOURCE_COMMENT}'"
        )
    )


def downgrade() -> None:
    op.alter_column(
        "assist_models",
        "source",
        server_default=sa.text("'path'"),
        existing_type=sa.String(length=16),
        existing_nullable=False,
    )
    op.execute(
        sa.text(
            """
            UPDATE assist_models
            SET source = 'path'
            WHERE source = 'remote'
            """
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN assist_models.source IS "
            "'path | upload | ml_model | preset；权重来源；索引'"
        )
    )
