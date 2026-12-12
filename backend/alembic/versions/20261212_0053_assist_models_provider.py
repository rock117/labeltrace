"""assist_models.provider + provider_options

Revision ID: 20261212_0053
Revises: 20261210_0052
Create Date: 2026-12-12
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261212_0053"
down_revision: Union[str, None] = "20261210_0052"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.add_column(
        "assist_models",
        sa.Column(
            "provider",
            sa.String(length=64),
            nullable=False,
            server_default=sa.text("'local'"),
            comment=(
                "推理集成身份（Provider id）：默认 local；远程为具名 id（勿用笼统 http）；"
                "索引"
            ),
        ),
    )
    op.add_column(
        "assist_models",
        sa.Column(
            "provider_options",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=True,
            comment=(
                "Provider 配置 JSON：如 driver=http_json、base_url、timeout_s、"
                "api_key_env、remote_model_id；可空；密钥只写 ENV 名"
            ),
        ),
    )
    op.create_index(
        "ix_assist_models_provider", "assist_models", ["provider"], unique=False
    )
    op.execute(
        "COMMENT ON COLUMN assist_models.provider IS "
        "'推理集成身份（Provider id）：默认 local；远程为具名 id（勿用笼统 http）；索引'"
    )
    op.execute(
        "COMMENT ON COLUMN assist_models.provider_options IS "
        "'Provider 配置 JSON：如 driver=http_json、base_url、timeout_s、"
        "api_key_env、remote_model_id；可空；密钥只写 ENV 名'"
    )
    op.execute(
        "COMMENT ON TABLE assist_models IS "
        "'平台级 AI 辅助模型目录：标注台可选用的 detect/segment 权重条目，与项目 ml_models 分离。"
        "主键：id。"
        "索引：slug 唯一；kind；enabled；source；ml_model_id；provider；"
        "部分唯一索引 uq_assist_models_kind_default(kind) WHERE is_default AND is_deleted = 0；"
        "关系：ml_model_id 逻辑对应 ml_models.id，无数据库外键；"
        "xal_type 为任务类型（local 推理路由权威字段，上传必填；无索引/外键）。"
        "provider 为推理集成身份（默认 local；远程为具名 id，可用 http_json 驱动）。"
        "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。'"
    )


def downgrade() -> None:
    op.drop_index("ix_assist_models_provider", table_name="assist_models")
    op.drop_column("assist_models", "provider_options")
    op.drop_column("assist_models", "provider")
