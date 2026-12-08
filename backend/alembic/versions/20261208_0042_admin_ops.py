"""admin ops: users.is_disabled + assist_models source fields

Revision ID: 20261208_0042
Revises: 20261208_0041
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0042"
down_revision: Union[str, None] = "20261208_0041"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "is_disabled",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="是否禁用；与审核/软删独立；禁用后不可登录；索引",
        ),
    )
    op.create_index("ix_users_is_disabled", "users", ["is_disabled"])
    op.execute(
        "COMMENT ON COLUMN users.is_disabled IS "
        "'是否禁用；与审核/软删独立；禁用后不可登录；索引'"
    )

    op.add_column(
        "assist_models",
        sa.Column(
            "description",
            sa.Text(),
            nullable=True,
            comment="模型说明，可空",
        ),
    )
    op.add_column(
        "assist_models",
        sa.Column(
            "source",
            sa.String(16),
            nullable=False,
            server_default="path",
            comment="path | upload | ml_model；权重来源",
        ),
    )
    op.add_column(
        "assist_models",
        sa.Column(
            "storage_backend",
            sa.String(32),
            nullable=True,
            comment="upload/ml_model 时 BlobStore backend；可空",
        ),
    )
    op.add_column(
        "assist_models",
        sa.Column(
            "storage_key",
            sa.Text(),
            nullable=True,
            comment="upload/ml_model 时 BlobStore key；可空",
        ),
    )
    op.add_column(
        "assist_models",
        sa.Column(
            "ml_model_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="逻辑引用 ml_models.id；无数据库外键；可空",
        ),
    )
    op.create_index("ix_assist_models_source", "assist_models", ["source"])
    op.create_index(
        "ix_assist_models_ml_model_id", "assist_models", ["ml_model_id"]
    )


def downgrade() -> None:
    op.drop_index("ix_assist_models_ml_model_id", table_name="assist_models")
    op.drop_index("ix_assist_models_source", table_name="assist_models")
    op.drop_column("assist_models", "ml_model_id")
    op.drop_column("assist_models", "storage_key")
    op.drop_column("assist_models", "storage_backend")
    op.drop_column("assist_models", "source")
    op.drop_column("assist_models", "description")
    op.drop_index("ix_users_is_disabled", table_name="users")
    op.drop_column("users", "is_disabled")
