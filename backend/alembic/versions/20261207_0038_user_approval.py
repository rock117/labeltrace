"""用户审核状态与注册审核开关。

Revision ID: 20261207_0038
Revises: 20261207_0037
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261207_0038"
down_revision: Union[str, None] = "20261207_0037"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_USERS_TABLE = (
    "平台注册账号。"
    "主键：id。"
    "索引：username 唯一；approval_status。"
    "is_platform_admin 无单独索引。"
    "约束：ck_users_approval_status 限定 approved、pending、rejected。"
    "关系：无数据库外键；memberships.user_id、dataset_assets.assignee_user_id "
    "以及各表 created_by / updated_by 以字符串保存 users.id。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

_SETTINGS_TABLE = (
    "平台级开关，全库一行（id 固定为 1）。"
    "主键：id。"
    "索引：is_deleted。无其它业务索引。"
    "约束：ck_system_settings_singleton 要求 id = 1。"
    "关系：无外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "users",
        sa.Column(
            "approval_status",
            sa.String(length=16),
            nullable=False,
            server_default="approved",
            comment="账号审核：approved 可用，pending 待审核，rejected 未通过；默认 approved；索引",
        ),
    )
    op.create_index("ix_users_approval_status", "users", ["approval_status"])
    op.create_check_constraint(
        "ck_users_approval_status",
        "users",
        "approval_status IN ('approved', 'pending', 'rejected')",
    )
    op.execute(
        "COMMENT ON COLUMN users.approval_status IS "
        "'账号审核：approved 可用，pending 待审核，rejected 未通过；默认 approved；索引'"
    )
    op.execute("COMMENT ON TABLE users IS " + _sql_literal(_USERS_TABLE))

    op.create_table(
        "system_settings",
        sa.Column("id", sa.SmallInteger(), primary_key=True, comment="主键，固定为 1"),
        sa.Column(
            "registration_requires_approval",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment=(
                "为真时新注册用户为 pending，须超管通过后才能登录；"
                "为假时注册即为 approved"
            ),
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
            sa.String(length=64),
            nullable=True,
            comment="软删除人，存 users.id 字符串；无数据库外键；恢复时清空",
        ),
        sa.CheckConstraint("id = 1", name="ck_system_settings_singleton"),
        comment=_SETTINGS_TABLE,
    )
    op.create_index(
        "ix_system_settings_is_deleted", "system_settings", ["is_deleted"]
    )
    op.execute(
        "INSERT INTO system_settings (id, registration_requires_approval, is_deleted) "
        "VALUES (1, false, 0)"
    )


def downgrade() -> None:
    op.drop_index("ix_system_settings_is_deleted", table_name="system_settings")
    op.drop_table("system_settings")
    op.drop_constraint("ck_users_approval_status", "users", type_="check")
    op.drop_index("ix_users_approval_status", table_name="users")
    op.drop_column("users", "approval_status")


def _sql_literal(value: str) -> str:
    return "'" + value.replace("'", "''") + "'"
