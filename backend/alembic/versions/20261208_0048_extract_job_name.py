"""frame_extract_jobs.name：抽帧任务显示名

Revision ID: 20261208_0048
Revises: 20261208_0047
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261208_0048"
down_revision: Union[str, None] = "20261208_0047"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = "任务显示名；可改；空则 UI 回退视频名+参数；非主键/外键/索引"

_TABLE = (
    "一次抽帧设置与进度。产出的 frame 挂在 assets，不进目录平铺。"
    "主键：id。"
    "索引：project_id、video_asset_id、job_id、status。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "video_asset_id → assets.id ON DELETE RESTRICT；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "assets.extract_job_id 逻辑指向本表 id，无外键；"
    "name 为任务显示名（可改），无外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "frame_extract_jobs",
        sa.Column("name", sa.String(length=256), nullable=True, comment=_COL),
    )
    op.execute(sa.text(f"COMMENT ON COLUMN frame_extract_jobs.name IS '{_COL}'"))
    op.execute(sa.text(f"COMMENT ON TABLE frame_extract_jobs IS '{_TABLE}'"))


def downgrade() -> None:
    op.drop_column("frame_extract_jobs", "name")
