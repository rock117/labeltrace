"""assets 增加 frame_count / size_bytes（素材库展示用）。

Revision ID: 20261203_0028
Revises: 20261201_0027
Create Date: 2026-12-03
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261203_0028"
down_revision: Union[str, Sequence[str], None] = "20261201_0027"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "assets",
        sa.Column("frame_count", sa.Integer(), nullable=True),
    )
    op.add_column(
        "assets",
        sa.Column("size_bytes", sa.Integer(), nullable=True),
    )
    op.execute(
        "COMMENT ON COLUMN assets.frame_count IS "
        "'视频总帧数；优先容器 nb_frames，否则按时长×帧率估算写入；"
        "历史行可空。列表展示用，禁止运行时解码数帧'"
    )
    op.execute(
        "COMMENT ON COLUMN assets.size_bytes IS "
        "'对象字节数（上传 len 或入库文件 size）；历史行可空'"
    )


def downgrade() -> None:
    op.drop_column("assets", "size_bytes")
    op.drop_column("assets", "frame_count")
