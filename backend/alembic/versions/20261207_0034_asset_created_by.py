"""assets.created_by

Revision ID: 20261207_0034
Revises: 20261207_0033
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0034"
down_revision: Union[str, None] = "20261207_0033"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "assets",
        sa.Column(
            "created_by",
            sa.String(length=64),
            nullable=True,
            comment="上传/创建者 users.id 字符串；可空（历史行）；无数据库外键；索引",
        ),
    )
    op.create_index("ix_assets_created_by", "assets", ["created_by"])
    op.execute(
        "COMMENT ON COLUMN assets.created_by IS "
        "'上传/创建者 users.id 字符串；可空（历史行）；无数据库外键；索引'"
    )
    op.execute(
        "COMMENT ON TABLE assets IS "
        "'素材：image / video / frame，二进制按 content_hash 落 BlobStore。"
        "主键：id。"
        "索引：project_id、media_kind、parent_video_id、extract_job_id、"
        "classify_segment_id、library_id、import_id、created_by；"
        "部分唯一索引 uq_asset_project_hash_media(project_id, content_hash) "
        "WHERE media_kind IN (''image'',''video'')；"
        "部分唯一索引 uq_frame_extract_frame_index(extract_job_id, frame_index) "
        "WHERE media_kind = ''frame'' AND extract_job_id IS NOT NULL。"
        "关系：project_id → projects.id ON DELETE CASCADE；"
        "parent_video_id → assets.id ON DELETE RESTRICT；"
        "library_id → libraries.id ON DELETE SET NULL（主展示库，可空；"
        "多库挂载以 library_assets 为准）；"
        "created_by 逻辑对应用户 id（字符串），无数据库外键，可空（历史行）；"
        "extract_job_id 逻辑对应 frame_extract_jobs.id，无外键；"
        "classify_segment_id 逻辑对应 video_classify_segments.id，无外键；"
        "import_id 逻辑对应 dataset_imports.id，无外键；"
        "被 dataset_assets.asset_id（RESTRICT）、annotations.asset_id（CASCADE）、"
        "asset_tags.asset_id（CASCADE）、frame_extract_jobs.video_asset_id（CASCADE）、"
        "video_classify_segments.video_asset_id（CASCADE）引用。'"
    )


def downgrade() -> None:
    op.drop_index("ix_assets_created_by", table_name="assets")
    op.drop_column("assets", "created_by")
