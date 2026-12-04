"""video_classify_segments: interval_ms/max_frames → frame_stride。

已应用 0030（旧列）的库在此迁移；若 0030 已是 frame_stride 则跳过。

Revision ID: 20261204_0031
Revises: 20261204_0030
Create Date: 2026-12-04
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261204_0031"
down_revision: Union[str, Sequence[str], None] = "20261204_0030"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    bind = op.get_bind()
    cols = {
        r[0]
        for r in bind.execute(
            sa.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'video_classify_segments'"
            )
        )
    }
    if "interval_ms" in cols and "frame_stride" not in cols:
        op.add_column(
            "video_classify_segments",
            sa.Column(
                "frame_stride",
                sa.Integer(),
                nullable=False,
                server_default="1",
            ),
        )
        op.execute(
            "UPDATE video_classify_segments SET frame_stride = 1"
        )
        op.drop_column("video_classify_segments", "interval_ms")
    if "max_frames" in cols:
        op.drop_column("video_classify_segments", "max_frames")
    if "frame_stride" in cols or "interval_ms" in cols:
        op.execute(
            "COMMENT ON COLUMN video_classify_segments.frame_stride IS "
            "'采样帧步长：段内每隔 N 帧取 1 帧；1=逐帧；无上限'"
        )


def downgrade() -> None:
    bind = op.get_bind()
    cols = {
        r[0]
        for r in bind.execute(
            sa.text(
                "SELECT column_name FROM information_schema.columns "
                "WHERE table_name = 'video_classify_segments'"
            )
        )
    }
    if "max_frames" not in cols:
        op.add_column(
            "video_classify_segments",
            sa.Column("max_frames", sa.Integer(), nullable=True),
        )
    if "frame_stride" in cols and "interval_ms" not in cols:
        op.add_column(
            "video_classify_segments",
            sa.Column(
                "interval_ms",
                sa.Integer(),
                nullable=False,
                server_default="1000",
            ),
        )
        op.drop_column("video_classify_segments", "frame_stride")
