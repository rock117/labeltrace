"""dataset_tags：数据集与项目标签挂载

Revision ID: 20261226_0064
Revises: 20261215_0063
Create Date: 2026-12-26
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261226_0064"
down_revision: Union[str, None] = "20261215_0063"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "数据集与标签的关联。"
    "主键：(dataset_id, tag_id)。"
    "索引：tag_id；唯一约束 uq_dataset_tag(dataset_id, tag_id) 与主键同列。"
    "关系：dataset_id → datasets.id ON DELETE RESTRICT；"
    "tag_id → tags.id ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_TAGS_TABLE = (
    "项目级扁平标签词表，可同时挂到本项目数据集与素材。"
    "主键：id。"
    "索引：project_id；部分唯一索引 uq_tag_project_name(project_id, name) WHERE is_deleted = 0。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 asset_tags.tag_id、dataset_tags.tag_id 引用，ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_DATASETS_TABLE = (
    "数据集工作区：当前要标哪些图、启用哪些标注类型、是否开启标注审核。可改；发版另见 dataset_versions。"
    "主键：id。"
    "索引：project_id。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 dataset_class_refs、dataset_assets、dataset_tags、annotations、dataset_versions 引用，ON DELETE RESTRICT；"
    "被 dataset_imports.dataset_id、ingest_runs.dataset_id 引用，ON DELETE SET NULL。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_TAGS_TABLE_OLD = (
    "项目级扁平标签，用于跨目录筛选素材。"
    "主键：id。"
    "索引：project_id；部分唯一索引 uq_tag_project_name(project_id, name) WHERE is_deleted = 0。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 asset_tags.tag_id 引用，ON DELETE RESTRICT。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_DATASETS_TABLE_OLD = (
    "数据集工作区：当前要标哪些图、启用哪些标注类型、是否开启标注审核。可改；发版另见 dataset_versions。"
    "主键：id。"
    "索引：project_id。"
    "关系：project_id → projects.id ON DELETE RESTRICT；"
    "created_by 逻辑对应用户 id（字符串），无数据库外键；"
    "被 dataset_class_refs、dataset_assets、annotations、dataset_versions 引用，ON DELETE RESTRICT；"
    "被 dataset_imports.dataset_id、ingest_runs.dataset_id 引用，ON DELETE SET NULL。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.create_table(
        "dataset_tags",
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            nullable=False,
            comment="主键之一；外键 → datasets.id，ON DELETE RESTRICT",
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
            ["dataset_id"], ["datasets.id"], ondelete="RESTRICT"
        ),
        sa.ForeignKeyConstraint(["tag_id"], ["tags.id"], ondelete="RESTRICT"),
        sa.PrimaryKeyConstraint("dataset_id", "tag_id"),
        sa.UniqueConstraint("dataset_id", "tag_id", name="uq_dataset_tag"),
        comment=_TABLE,
    )
    op.create_index("ix_dataset_tags_tag_id", "dataset_tags", ["tag_id"])
    op.create_index(
        "ix_dataset_tags_is_deleted", "dataset_tags", ["is_deleted"]
    )
    op.execute(sa.text(f"COMMENT ON TABLE dataset_tags IS '{_TABLE}'"))
    op.execute(sa.text(f"COMMENT ON TABLE tags IS '{_TAGS_TABLE}'"))
    op.execute(sa.text(f"COMMENT ON TABLE datasets IS '{_DATASETS_TABLE}'"))


def downgrade() -> None:
    op.execute(sa.text(f"COMMENT ON TABLE tags IS '{_TAGS_TABLE_OLD}'"))
    op.execute(sa.text(f"COMMENT ON TABLE datasets IS '{_DATASETS_TABLE_OLD}'"))
    op.drop_index("ix_dataset_tags_is_deleted", table_name="dataset_tags")
    op.drop_index("ix_dataset_tags_tag_id", table_name="dataset_tags")
    op.drop_table("dataset_tags")
