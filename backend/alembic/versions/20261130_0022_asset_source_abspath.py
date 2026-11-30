"""assets 增加硬链接源文件绝对路径。

Revision ID: 20261130_0022
Revises: 20261130_0021
Create Date: 2026-11-30
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261130_0022"
down_revision: Union[str, Sequence[str], None] = "20261130_0021"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "assets",
        sa.Column("source_abspath", sa.String(4096), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN assets.source_abspath IS "
        "'服务端硬链接入库时的源文件绝对路径；仅 origin=ingest 写入，可空。无索引、无外键'"
    )
    op.execute(
        "COMMENT ON COLUMN assets.source_path IS "
        "'相对路径：入库根下或导入包内；可空。不当 Blob 定位键'"
    )


def downgrade() -> None:
    op.execute(
        "COMMENT ON COLUMN assets.source_path IS '服务端入库时的源路径，可空'"
    )
    op.drop_column("assets", "source_abspath")
