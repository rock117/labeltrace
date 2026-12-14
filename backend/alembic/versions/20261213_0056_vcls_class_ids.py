"""video_classify_segments.class_ids：同一时间段多个整图类

Revision ID: 20261213_0056
Revises: 20261213_0055
Create Date: 2026-12-13
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision: str = "20261213_0056"
down_revision: Union[str, None] = "20261213_0055"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = (
    "本段全部类别 id（字符串 UUID），至少 1 个、去重保序；"
    "第一项等于 class_id。无外键，删除类别前由服务校验。"
)

_CLASS_ID = (
    "外键 → project_classes.id，ON DELETE RESTRICT；索引；"
    "与 class_ids 第一项同步"
)

_TABLE = (
    "数据集上对视频的分类时间段；每段至少一个类别（class_ids），"
    "同一时间区间上的多个整图类写在同一段，段与段的时间不得重叠。"
    "采样后产出 frame 加入数据集，并按 class_ids 各写一条 classification。"
    "主键：id。"
    "索引：dataset_id、video_asset_id、class_id、job_id、status。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "video_asset_id → assets.id ON DELETE RESTRICT；"
    "class_id → project_classes.id ON DELETE RESTRICT（与 class_ids 第一项同步）；"
    "class_ids 无外键，删除类别前由服务校验是否仍被任一段引用；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "assets.classify_segment_id 逻辑指向本表 id，无外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "video_classify_segments",
        sa.Column("class_ids", JSONB, nullable=True),
    )
    op.execute(
        "UPDATE video_classify_segments "
        "SET class_ids = jsonb_build_array(class_id::text) "
        "WHERE class_ids IS NULL"
    )
    op.alter_column(
        "video_classify_segments",
        "class_ids",
        existing_type=JSONB,
        nullable=False,
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.class_ids IS $lt$"
        + _COL
        + "$lt$"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.class_id IS $lt$"
        + _CLASS_ID
        + "$lt$"
    )
    op.execute(
        "COMMENT ON TABLE video_classify_segments IS $lt$" + _TABLE + "$lt$"
    )


def downgrade() -> None:
    op.drop_column("video_classify_segments", "class_ids")
