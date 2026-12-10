"""system_settings.ingest_allow_roots

Revision ID: 20261210_0051
Revises: 20261209_0050
Create Date: 2026-12-10
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261210_0051"
down_revision: Union[str, None] = "20261209_0050"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = (
    "服务器入库白名单根目录；多个用 ; 分隔。"
    "非空（含空字符串）时覆盖环境变量 INGEST_ALLOW_ROOTS；"
    "NULL 表示未在库中配置，回退环境变量"
)


def upgrade() -> None:
    op.add_column(
        "system_settings",
        sa.Column(
            "ingest_allow_roots",
            sa.Text(),
            nullable=True,
            comment=_COL,
        ),
    )
    op.execute(
        "COMMENT ON COLUMN system_settings.ingest_allow_roots IS "
        "'服务器入库白名单根目录；多个用 ; 分隔。"
        "非空（含空字符串）时覆盖环境变量 INGEST_ALLOW_ROOTS；"
        "NULL 表示未在库中配置，回退环境变量'"
    )


def downgrade() -> None:
    op.drop_column("system_settings", "ingest_allow_roots")
