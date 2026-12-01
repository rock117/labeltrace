"""library_assets：素材可挂多个素材库（Blob 仍一份）。

Revision ID: 20261201_0025
Revises: 20261130_0024
Create Date: 2026-12-01
"""

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261201_0025"
down_revision: Union[str, Sequence[str], None] = "20261130_0024"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "素材库与库可见素材的挂载关系：同一 image/video 可出现在多个素材库，"
    "Blob 仍按 content_hash 只存一份（local / MinIO 均适用）。"
    "主键：(library_id, asset_id)。"
    "索引：无额外索引（主键即覆盖双向查找）。"
    "关系：library_id → libraries.id ON DELETE CASCADE；"
    "asset_id → assets.id ON DELETE CASCADE。"
)


def upgrade() -> None:
    op.create_table(
        "library_assets",
        sa.Column("library_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column("asset_id", postgresql.UUID(as_uuid=True), nullable=False),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
        ),
        sa.ForeignKeyConstraint(
            ["library_id"], ["libraries.id"], ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(["asset_id"], ["assets.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("library_id", "asset_id", name="pk_library_assets"),
        comment=_TABLE,
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN library_assets.library_id IS "
            "'主键之一；外键 → libraries.id，ON DELETE CASCADE'"
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN library_assets.asset_id IS "
            "'主键之一；外键 → assets.id，ON DELETE CASCADE'"
        )
    )
    op.execute(
        sa.text(
            "COMMENT ON COLUMN library_assets.created_at IS "
            "'挂入该素材库的时间'"
        )
    )
    # 回填：已有库可见素材
    op.execute(
        sa.text(
            """
            INSERT INTO library_assets (library_id, asset_id, created_at)
            SELECT a.library_id, a.id, COALESCE(a.created_at, now())
            FROM assets a
            WHERE a.library_id IS NOT NULL
              AND a.library_visible IS TRUE
              AND a.media_kind IN ('image', 'video')
            ON CONFLICT DO NOTHING
            """
        )
    )


def downgrade() -> None:
    op.drop_table("library_assets")
