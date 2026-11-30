"""folders → libraries；assets.folder_id → library_id。

Revision ID: 20261130_0023
Revises: 20261130_0022
Create Date: 2026-11-30
"""

from typing import Sequence, Union

from alembic import op

revision: str = "20261130_0023"
down_revision: Union[str, Sequence[str], None] = "20261130_0022"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_LIBRARIES_TABLE = (
    "项目内可嵌套素材库，只整理库可见素材；顶层 parent_id 为空（非产品「根目录」）。"
    "主键：id。"
    "索引：project_id、parent_id；"
    "部分唯一索引 uq_library_root_name(project_id, name) WHERE parent_id IS NULL；"
    "部分唯一索引 uq_library_child_name(project_id, parent_id, name) WHERE parent_id IS NOT NULL。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "parent_id → libraries.id ON DELETE CASCADE（自关联）；"
    "被 assets.library_id 引用，ON DELETE SET NULL。"
)

_ASSETS_TABLE = (
    "素材：image / video / frame，二进制按 content_hash 落 BlobStore。"
    "主键：id。"
    "索引：project_id、media_kind、parent_video_id、extract_job_id、library_id、import_id；"
    "部分唯一索引 uq_asset_project_hash_media(project_id, content_hash) "
    "WHERE media_kind IN ('image','video')；"
    "部分唯一索引 uq_frame_extract_frame_index(extract_job_id, frame_index) "
    "WHERE media_kind = 'frame' AND extract_job_id IS NOT NULL。"
    "关系：project_id → projects.id ON DELETE CASCADE；"
    "parent_video_id → assets.id ON DELETE RESTRICT；"
    "library_id → libraries.id ON DELETE SET NULL；"
    "extract_job_id 逻辑对应 frame_extract_jobs.id，无外键；"
    "import_id 逻辑对应 dataset_imports.id，无外键；"
    "被 dataset_assets.asset_id（RESTRICT）、annotations.asset_id（CASCADE）、"
    "asset_tags.asset_id（CASCADE）、frame_extract_jobs.video_asset_id（CASCADE）引用。"
)

_PROJECTS_TABLE = (
    "项目，租户边界。"
    "主键：id。"
    "索引：无额外索引。"
    "关系：被 memberships、libraries、assets、tags、project_classes、datasets、"
    "frame_extract_jobs、dataset_imports、ingest_runs 以 project_id 引用，"
    "ON DELETE CASCADE。"
)


def upgrade() -> None:
    # 先摘掉 assets → folders 外键，再改表名
    op.drop_constraint("assets_folder_id_fkey", "assets", type_="foreignkey")
    op.drop_index("ix_assets_folder_id", table_name="assets")
    op.alter_column("assets", "folder_id", new_column_name="library_id")

    op.rename_table("folders", "libraries")
    op.drop_index("ix_folders_project_id", table_name="libraries")
    op.drop_index("ix_folders_parent_id", table_name="libraries")
    op.drop_index("uq_folder_root_name", table_name="libraries")
    op.drop_index("uq_folder_child_name", table_name="libraries")
    op.create_index("ix_libraries_project_id", "libraries", ["project_id"])
    op.create_index("ix_libraries_parent_id", "libraries", ["parent_id"])
    op.create_index(
        "uq_library_root_name",
        "libraries",
        ["project_id", "name"],
        unique=True,
        postgresql_where="parent_id IS NULL",
    )
    op.create_index(
        "uq_library_child_name",
        "libraries",
        ["project_id", "parent_id", "name"],
        unique=True,
        postgresql_where="parent_id IS NOT NULL",
    )

    op.create_foreign_key(
        "assets_library_id_fkey",
        "assets",
        "libraries",
        ["library_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_assets_library_id", "assets", ["library_id"])

    # 自关联 FK 名随表改（PostgreSQL rename_table 通常保留约束名）
    op.execute(
        "ALTER TABLE libraries RENAME CONSTRAINT folders_pkey TO libraries_pkey"
    )
    op.execute(
        "ALTER TABLE libraries RENAME CONSTRAINT folders_project_id_fkey "
        "TO libraries_project_id_fkey"
    )
    op.execute(
        "ALTER TABLE libraries RENAME CONSTRAINT folders_parent_id_fkey "
        "TO libraries_parent_id_fkey"
    )

    def _cmt(text: str) -> str:
        return text.replace("'", "''")

    op.execute(f"COMMENT ON TABLE libraries IS '{_cmt(_LIBRARIES_TABLE)}'")
    op.execute(
        "COMMENT ON COLUMN libraries.id IS '主键'"
    )
    op.execute(
        "COMMENT ON COLUMN libraries.project_id IS "
        "'外键 → projects.id，ON DELETE CASCADE；索引；两条部分唯一索引的前缀'"
    )
    op.execute(
        "COMMENT ON COLUMN libraries.parent_id IS "
        "'外键 → libraries.id（父素材库），ON DELETE CASCADE；顶层为空；索引'"
    )
    op.execute(
        "COMMENT ON COLUMN libraries.name IS "
        "'素材库名；同级唯一（顶层与子库分别由部分唯一索引保证）'"
    )
    op.execute(
        "COMMENT ON COLUMN libraries.path IS '面包屑路径，便于展示，非存储定位键'"
    )
    op.execute(
        "COMMENT ON COLUMN libraries.created_at IS '创建时间'"
    )
    op.execute(
        "COMMENT ON COLUMN assets.library_id IS "
        "'外键 → libraries.id，ON DELETE SET NULL；库可见素材所在素材库；索引'"
    )
    op.execute(
        "COMMENT ON COLUMN assets.library_visible IS "
        "'是否出现在素材库浏览列表；抽帧与导入图默认 false'"
    )
    op.execute(f"COMMENT ON TABLE assets IS '{_cmt(_ASSETS_TABLE)}'")
    op.execute(f"COMMENT ON TABLE projects IS '{_cmt(_PROJECTS_TABLE)}'")


def downgrade() -> None:
    op.drop_constraint("assets_library_id_fkey", "assets", type_="foreignkey")
    op.drop_index("ix_assets_library_id", table_name="assets")
    op.alter_column("assets", "library_id", new_column_name="folder_id")

    op.execute(
        "ALTER TABLE libraries RENAME CONSTRAINT libraries_pkey TO folders_pkey"
    )
    op.execute(
        "ALTER TABLE libraries RENAME CONSTRAINT libraries_project_id_fkey "
        "TO folders_project_id_fkey"
    )
    op.execute(
        "ALTER TABLE libraries RENAME CONSTRAINT libraries_parent_id_fkey "
        "TO folders_parent_id_fkey"
    )

    op.drop_index("uq_library_child_name", table_name="libraries")
    op.drop_index("uq_library_root_name", table_name="libraries")
    op.drop_index("ix_libraries_parent_id", table_name="libraries")
    op.drop_index("ix_libraries_project_id", table_name="libraries")
    op.rename_table("libraries", "folders")
    op.create_index("ix_folders_project_id", "folders", ["project_id"])
    op.create_index("ix_folders_parent_id", "folders", ["parent_id"])
    op.create_index(
        "uq_folder_root_name",
        "folders",
        ["project_id", "name"],
        unique=True,
        postgresql_where="parent_id IS NULL",
    )
    op.create_index(
        "uq_folder_child_name",
        "folders",
        ["project_id", "parent_id", "name"],
        unique=True,
        postgresql_where="parent_id IS NOT NULL",
    )
    op.create_foreign_key(
        "assets_folder_id_fkey",
        "assets",
        "folders",
        ["folder_id"],
        ["id"],
        ondelete="SET NULL",
    )
    op.create_index("ix_assets_folder_id", "assets", ["folder_id"])
