"""notifications：账号级站内通知

Revision ID: 20261208_0045
Revises: 20261208_0044
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0045"
down_revision: Union[str, None] = "20261208_0044"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "账号级站内通知（任务终态等）；按 user_id 投递。"
    "主键：id。"
    "索引：(user_id, created_at)；部分索引 user_id WHERE read_at IS NULL。"
    "关系：user_id 逻辑对应用户 users.id（字符串），无数据库外键；"
    "ref.job_id / project_id 逻辑对应 jobs / projects，无数据库外键。"
    "无软删除。"
)


def upgrade() -> None:
    op.create_table(
        "notifications",
        sa.Column(
            "id",
            postgresql.UUID(as_uuid=True),
            primary_key=True,
            nullable=False,
            comment="主键",
        ),
        sa.Column(
            "user_id",
            sa.String(64),
            nullable=False,
            comment="接收人 users.id 字符串；索引；无数据库外键",
        ),
        sa.Column(
            "kind",
            sa.String(64),
            nullable=False,
            comment="通知类型，如 job.succeeded / job.failed / job.cancelled",
        ),
        sa.Column("title", sa.String(256), nullable=False, comment="标题"),
        sa.Column("body", sa.Text(), nullable=True, comment="摘要正文，可空"),
        sa.Column(
            "ref",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="引用：job_id / project_id / job_type 等",
        ),
        sa.Column(
            "read_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="已读时间；空=未读；部分索引",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="创建时间；与 user_id 组成列表索引",
        ),
        comment=_TABLE,
    )
    op.create_index(
        "ix_notifications_user_created",
        "notifications",
        ["user_id", "created_at"],
    )
    op.create_index(
        "ix_notifications_user_unread",
        "notifications",
        ["user_id"],
        postgresql_where=sa.text("read_at IS NULL"),
    )
    op.execute(f"COMMENT ON TABLE notifications IS '{_TABLE}'")


def downgrade() -> None:
    op.drop_index("ix_notifications_user_unread", table_name="notifications")
    op.drop_index("ix_notifications_user_created", table_name="notifications")
    op.drop_table("notifications")
