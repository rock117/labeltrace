"""video_classify_segments 与 assets.classify_segment_id。

Revision ID: 20261204_0030
Revises: 20261204_0029
Create Date: 2026-12-04
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261204_0030"
down_revision: Union[str, Sequence[str], None] = "20261204_0029"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SEG_TABLE = (
    "数据集上对视频的分类时间段；每段恰好一个类别。"
    "采样后产出 frame 入集并写 classification。"
    "主键：id。"
    "索引：dataset_id、video_asset_id、class_id、job_id、status。"
    "关系：dataset_id → datasets.id ON DELETE CASCADE；"
    "video_asset_id → assets.id ON DELETE CASCADE；"
    "class_id → project_classes.id ON DELETE RESTRICT；"
    "job_id → jobs.id ON DELETE SET NULL；"
    "assets.classify_segment_id 逻辑指向本表 id，无外键。"
)

_ASSET_TABLE = (
    "素材：image / video / frame，二进制按 content_hash 落 BlobStore。"
    "主键：id。"
    "索引：project_id、media_kind、parent_video_id、extract_job_id、"
    "classify_segment_id、library_id、import_id；"
    "部分唯一索引 uq_asset_project_hash_media(project_id, content_hash) "
    "WHERE media_kind IN ('image','video')；"
    "部分唯一索引 uq_frame_extract_frame_index(extract_job_id, frame_index) "
    "WHERE media_kind = 'frame' AND extract_job_id IS NOT NULL。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "parent_video_id → assets.id ON DELETE RESTRICT；"
    "library_id → libraries.id ON DELETE SET NULL（主展示库，可空；"
    "多库挂载以 library_assets 为准）；"
    "extract_job_id 逻辑对应 frame_extract_jobs.id，无外键；"
    "classify_segment_id 逻辑对应 video_classify_segments.id，无外键；"
    "import_id 逻辑对应 dataset_imports.id，无外键；"
    "被 dataset_assets.asset_id（RESTRICT）、annotations.asset_id（CASCADE）、"
    "asset_tags.asset_id（CASCADE）、frame_extract_jobs.video_asset_id（CASCADE）、"
    "video_classify_segments.video_asset_id（CASCADE）引用。"
)


def upgrade() -> None:
    op.create_table(
        "video_classify_segments",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False),
        sa.Column("dataset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("video_asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("class_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("start_ms", sa.Integer(), nullable=False),
        sa.Column("end_ms", sa.Integer(), nullable=False),
        sa.Column("interval_ms", sa.Integer(), nullable=False, server_default="1000"),
        sa.Column("max_frames", sa.Integer(), nullable=True),
        sa.Column("status", sa.String(32), nullable=False, server_default="draft"),
        sa.Column(
            "stats",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
        ),
        sa.Column("error_message", sa.String(2048), nullable=True),
        sa.Column("job_id", postgresql.UUID(as_uuid=True), nullable=True),
        sa.Column("created_by", sa.String(128), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(["dataset_id"], ["datasets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["video_asset_id"], ["assets.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(
            ["class_id"], ["project_classes.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["job_id"], ["jobs.id"], ondelete="SET NULL"),
    )
    op.create_index(
        "ix_video_classify_segments_dataset_id",
        "video_classify_segments",
        ["dataset_id"],
    )
    op.create_index(
        "ix_video_classify_segments_video_asset_id",
        "video_classify_segments",
        ["video_asset_id"],
    )
    op.create_index(
        "ix_video_classify_segments_class_id",
        "video_classify_segments",
        ["class_id"],
    )
    op.create_index(
        "ix_video_classify_segments_job_id",
        "video_classify_segments",
        ["job_id"],
    )
    op.create_index(
        "ix_video_classify_segments_status",
        "video_classify_segments",
        ["status"],
    )
    # 注释含单引号（如 'image'），用 dollar-quote 避免 SQL 语法错误
    op.execute(f"COMMENT ON TABLE video_classify_segments IS $lt${_SEG_TABLE}$lt$")
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.id IS '主键'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.dataset_id IS "
        "'外键 → datasets.id，ON DELETE CASCADE；索引'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.video_asset_id IS "
        "'外键 → assets.id（源视频），ON DELETE CASCADE；索引'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.class_id IS "
        "'外键 → project_classes.id，ON DELETE RESTRICT；段唯一类别；索引'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.start_ms IS '段起点毫秒（含）'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.end_ms IS "
        "'段终点毫秒（不含）；须 > start_ms'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.interval_ms IS '采样时间间隔毫秒'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.max_frames IS "
        "'采样帧数上限；可空表示仅受间隔约束'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.status IS "
        "'draft | sampling | ready | failed；索引'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.stats IS 'sampled_count 等'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.error_message IS '失败原因'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.job_id IS "
        "'外键 → jobs.id，ON DELETE SET NULL；索引'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.created_by IS "
        "'创建人 users.id 字符串；无外键'"
    )
    op.execute(
        "COMMENT ON COLUMN video_classify_segments.created_at IS '创建时间'"
    )

    op.add_column(
        "assets",
        sa.Column("classify_segment_id", postgresql.UUID(as_uuid=True), nullable=True),
    )
    op.create_index(
        "ix_assets_classify_segment_id",
        "assets",
        ["classify_segment_id"],
    )
    op.execute(
        "COMMENT ON COLUMN assets.classify_segment_id IS "
        "'逻辑对应 video_classify_segments.id，无外键；"
        "视频分类采样产出的 frame 使用；索引'"
    )
    op.execute(f"COMMENT ON TABLE assets IS $lt${_ASSET_TABLE}$lt$")


def downgrade() -> None:
    op.drop_index("ix_assets_classify_segment_id", table_name="assets")
    op.drop_column("assets", "classify_segment_id")
    op.drop_index("ix_video_classify_segments_status", table_name="video_classify_segments")
    op.drop_index("ix_video_classify_segments_job_id", table_name="video_classify_segments")
    op.drop_index("ix_video_classify_segments_class_id", table_name="video_classify_segments")
    op.drop_index(
        "ix_video_classify_segments_video_asset_id", table_name="video_classify_segments"
    )
    op.drop_index(
        "ix_video_classify_segments_dataset_id", table_name="video_classify_segments"
    )
    op.drop_table("video_classify_segments")
