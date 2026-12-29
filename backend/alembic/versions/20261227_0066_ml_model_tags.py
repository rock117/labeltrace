"""ml_model_tags：项目模型与标签挂载

Revision ID: 20261227_0066
Revises: 20261226_0065
Create Date: 2026-12-27
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261227_0066"
down_revision: Union[str, None] = "20261226_0065"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "项目模型与标签的关联。"
    "主键：(model_id, tag_id)。"
    "索引：tag_id；唯一约束 uq_ml_model_tag(model_id, tag_id) 与主键同列。"
    "关系：model_id → ml_models.id ON DELETE RESTRICT；"
    "tag_id → tags.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_TAGS_TABLE = (
    "项目级扁平标签词表，可同时挂到本项目数据集、素材与项目模型。"
    "主键：id。"
    "索引：project_id；部分唯一索引 uq_tag_project_name(project_id, name) WHERE is_deleted = 0。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 asset_tags.tag_id、dataset_tags.tag_id、ml_model_tags.tag_id 引用，ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_ML_MODELS_TABLE = (
    "项目级模型注册表：外部导入或训练产物。"
    "主键：id。"
    "索引：project_id、training_run_id、version_id。desc 无索引。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "version_id → dataset_versions.id ON DELETE SET NULL；"
    "training_run_id → training_runs.id ON DELETE SET NULL；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 ml_model_files.model_id、ml_model_tags.model_id 引用 ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_TAGS_TABLE_OLD = (
    "项目级扁平标签词表，可同时挂到本项目数据集与素材。"
    "主键：id。"
    "索引：project_id；部分唯一索引 uq_tag_project_name(project_id, name) WHERE is_deleted = 0。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 asset_tags.tag_id、dataset_tags.tag_id 引用，ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_ML_MODELS_TABLE_OLD = (
    "项目级模型注册表：外部导入或训练产物。"
    "主键：id。"
    "索引：project_id、training_run_id、version_id。desc 无索引。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "version_id → dataset_versions.id ON DELETE SET NULL；"
    "training_run_id → training_runs.id ON DELETE SET NULL；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 ml_model_files.model_id 引用 ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.create_table(
        "ml_model_tags",
        sa.Column(
            "model_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="主键之一；外键 → ml_models.id，ON DELETE RESTRICT",
        ),
        sa.Column(
            "tag_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="主键之一；外键 → tags.id，ON DELETE RESTRICT；索引",
        ),
        sa.Column(
            "is_deleted",
            sa.SmallInteger(),
            nullable=False,
            server_default=sa.text("0"),
            comment="0 未删除，1 已删除；索引",
        ),
        sa.Column(
            "deleted_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="软删除时间，可空；恢复时清空",
        ),
        sa.Column(
            "deleted_by",
            sa.String(64),
            nullable=True,
            comment="软删除人，存 users.id 字符串；无数据库外键；恢复时清空",
        ),
        sa.ForeignKeyConstraint(
            ["model_id"], ["ml_models.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["tag_id"], ["tags.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("model_id", "tag_id"),
        sa.UniqueConstraint("model_id", "tag_id", name="uq_ml_model_tag"),
        comment=_TABLE,
    )
    op.create_index("ix_ml_model_tags_tag_id", "ml_model_tags", ["tag_id"])
    op.create_index(
        "ix_ml_model_tags_is_deleted", "ml_model_tags", ["is_deleted"]
    )
    op.execute(sa.text(f"COMMENT ON TABLE ml_model_tags IS '{_TABLE}'"))
    op.execute(sa.text(f"COMMENT ON TABLE tags IS '{_TAGS_TABLE}'"))
    op.execute(sa.text(f"COMMENT ON TABLE ml_models IS '{_ML_MODELS_TABLE}'"))


def downgrade() -> None:
    op.execute(sa.text(f"COMMENT ON TABLE tags IS '{_TAGS_TABLE_OLD}'"))
    op.execute(sa.text(f"COMMENT ON TABLE ml_models IS '{_ML_MODELS_TABLE_OLD}'"))
    op.drop_index("ix_ml_model_tags_is_deleted", table_name="ml_model_tags")
    op.drop_index("ix_ml_model_tags_tag_id", table_name="ml_model_tags")
    op.drop_table("ml_model_tags")
