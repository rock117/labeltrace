"""全表软删除列，名称唯一改为只约束未删除行，CASCADE 改为 RESTRICT。

Revision ID: 20261207_0037
Revises: 20261207_0036
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

import app.models  # noqa: F401
from app.db.base import Base

revision: str = "20261207_0037"
down_revision: Union[str, None] = "20261207_0036"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PARTIAL = (
    ("tags", "uq_tag_project_name", ["project_id", "name"], "is_deleted = 0"),
    (
        "project_classes",
        "uq_project_class_name",
        ["project_id", "name"],
        "is_deleted = 0",
    ),
    (
        "libraries",
        "uq_library_root_name",
        ["project_id", "name"],
        "parent_id IS NULL AND is_deleted = 0",
    ),
    (
        "libraries",
        "uq_library_child_name",
        ["project_id", "parent_id", "name"],
        "parent_id IS NOT NULL AND is_deleted = 0",
    ),
    (
        "assets",
        "uq_asset_project_hash_media",
        ["project_id", "content_hash"],
        "media_kind IN ('image', 'video') AND is_deleted = 0",
    ),
    (
        "assets",
        "uq_frame_extract_frame_index",
        ["extract_job_id", "frame_index"],
        "media_kind = 'frame' AND extract_job_id IS NOT NULL AND is_deleted = 0",
    ),
    (
        "annotations",
        "uq_annotation_dataset_asset",
        ["dataset_id", "asset_id"],
        "is_deleted = 0",
    ),
    (
        "prediction_items",
        "uq_prediction_run_asset",
        ["inference_run_id", "asset_id"],
        "is_deleted = 0",
    ),
    (
        "memberships",
        "uq_membership_project_user",
        ["project_id", "user_id"],
        "is_deleted = 0",
    ),
    (
        "dataset_class_refs",
        "uq_dataset_class_ref_idx",
        ["dataset_id", "idx"],
        "is_deleted = 0",
    ),
)


def _drop_name(table: str, name: str) -> None:
    op.execute(sa.text(f'ALTER TABLE "{table}" DROP CONSTRAINT IF EXISTS "{name}"'))
    op.execute(sa.text(f'DROP INDEX IF EXISTS "{name}"'))


def upgrade() -> None:
    # 本 revision 遍历「当前」ORM metadata；之后才建的表（如 system_settings）
    # 在空库升级时还不存在，必须跳过，否则全新库 / pytest 库无法 migrate。
    conn = op.get_bind()
    existing = set(sa.inspect(conn).get_table_names())

    for table in Base.metadata.tables.values():
        if table.name not in existing:
            continue
        op.add_column(
            table.name,
            sa.Column(
                "is_deleted",
                sa.SmallInteger(),
                nullable=False,
                server_default="0",
            ),
        )
        op.add_column(
            table.name,
            sa.Column("deleted_at", sa.DateTime(timezone=True), nullable=True),
        )
        op.add_column(
            table.name,
            sa.Column("deleted_by", sa.String(length=64), nullable=True),
        )
        op.create_index(f"ix_{table.name}_is_deleted", table.name, ["is_deleted"])

    op.add_column(
        "users",
        sa.Column(
            "is_platform_admin",
            sa.Boolean(),
            nullable=False,
            server_default=sa.false(),
        ),
    )

    for table, name, cols, where in _PARTIAL:
        if table not in existing:
            continue
        _drop_name(table, name)
        op.create_index(
            name,
            table,
            cols,
            unique=True,
            postgresql_where=sa.text(where),
        )

    fks = conn.execute(
        sa.text(
            """
            SELECT con.conname AS name,
                   con.conrelid::regclass::text AS tbl,
                   pg_get_constraintdef(con.oid) AS def
            FROM pg_constraint con
            WHERE con.contype = 'f'
              AND pg_get_constraintdef(con.oid) ILIKE '%ON DELETE CASCADE%'
            """
        )
    ).fetchall()
    for name, tbl, defin in fks:
        new_def = str(defin).replace("ON DELETE CASCADE", "ON DELETE RESTRICT")
        op.execute(sa.text(f'ALTER TABLE {tbl} DROP CONSTRAINT "{name}"'))
        op.execute(sa.text(f'ALTER TABLE {tbl} ADD CONSTRAINT "{name}" {new_def}'))

    # 注释只写「当时已存在」的列；勿用当前 ORM 全量列（后续 revision 才加的字段会报错）
    for table in Base.metadata.tables.values():
        if table.name not in existing:
            continue
        if table.comment:
            op.execute(
                sa.text(f'COMMENT ON TABLE "{table.name}" IS :c').bindparams(
                    c=table.comment
                )
            )
        live_cols = {c["name"] for c in sa.inspect(conn).get_columns(table.name)}
        for col in table.columns:
            if col.name not in live_cols or not col.comment:
                continue
            op.execute(
                sa.text(
                    f'COMMENT ON COLUMN "{table.name}"."{col.name}" IS :c'
                ).bindparams(c=col.comment)
            )


def downgrade() -> None:
    raise NotImplementedError("软删除列不回滚")
