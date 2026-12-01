"""assets 增加 source_root（显式入库根，禁止路径猜测）。

Revision ID: 20261201_0027
Revises: 20261201_0026
Create Date: 2026-12-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261201_0027"
down_revision: Union[str, Sequence[str], None] = "20261201_0026"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "assets",
        sa.Column("source_root", sa.String(2048), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN assets.source_root IS "
        "'服务端入库时的源根目录（当次 media_root/yolo_root）；"
        "仅 origin=ingest 显式写入，可空（历史行）。"
        "展示源目录只信本字段，禁止路径猜测'"
    )


def downgrade() -> None:
    op.drop_column("assets", "source_root")
