"""system_events：操作审计与关键错误

Revision ID: 20261209_0050
Revises: 20261209_0049
Create Date: 2026-12-09
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261209_0050"
down_revision: Union[str, None] = "20261209_0049"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "系统事件（操作审计 + 关键错误），供管理端「系统日志」查询。"
    "主键：id。"
    "索引：occurred_at；(kind, occurred_at)；(actor_user_id, occurred_at)；"
    "(project_id, occurred_at)；(action, occurred_at)；request_id。"
    "关系：actor_user_id / project_id / job_id / resource_id 均为逻辑引用，无数据库外键。"
    "无软删除；过期行可物理清理。"
)


def upgrade() -> None:
    op.create_table(
        "system_events",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True, nullable=False, comment="主键"),
        sa.Column(
            "occurred_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="发生时间；索引；列表默认降序",
        ),
        sa.Column("kind", sa.String(16), nullable=False, comment="audit | error；与 occurred_at 组成索引"),
        sa.Column("level", sa.String(16), nullable=False, server_default="info", comment="info | warning | error"),
        sa.Column(
            "actor_user_id",
            sa.String(64),
            nullable=True,
            comment="操作者 users.id；可空（系统）；索引前缀；无数据库外键",
        ),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="项目 id；可空；索引前缀；无数据库外键",
        ),
        sa.Column(
            "action",
            sa.String(96),
            nullable=False,
            comment="稳定点分码，如 dataset.create / http.500 / job.failed；索引前缀",
        ),
        sa.Column("resource_type", sa.String(64), nullable=True, comment="主资源类型，如 dataset / library / job"),
        sa.Column("resource_id", sa.String(64), nullable=True, comment="主资源 id 字符串；无数据库外键"),
        sa.Column("outcome", sa.String(32), nullable=True, comment="succeeded | failed | denied；可空"),
        sa.Column("request_id", sa.String(64), nullable=True, comment="请求 id；串 D11 日志；索引"),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="关联 jobs.id；可空；无数据库外键",
        ),
        sa.Column("http_method", sa.String(16), nullable=True, comment="HTTP 方法；可空"),
        sa.Column("http_path", sa.String(512), nullable=True, comment="HTTP 路径；可空"),
        sa.Column("http_status", sa.Integer(), nullable=True, comment="HTTP 状态码；可空"),
        sa.Column("summary", sa.String(512), nullable=False, comment="列表主文案；人可读短句"),
        sa.Column(
            "detail",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="追因 JSON；禁密码/token；堆栈须截断",
        ),
        comment=_TABLE,
    )
    op.create_index("ix_system_events_occurred_at", "system_events", ["occurred_at"])
    op.create_index("ix_system_events_kind_occurred", "system_events", ["kind", "occurred_at"])
    op.create_index("ix_system_events_actor_occurred", "system_events", ["actor_user_id", "occurred_at"])
    op.create_index("ix_system_events_project_occurred", "system_events", ["project_id", "occurred_at"])
    op.create_index("ix_system_events_action_occurred", "system_events", ["action", "occurred_at"])
    op.create_index("ix_system_events_request_id", "system_events", ["request_id"])


def downgrade() -> None:
    op.drop_index("ix_system_events_request_id", table_name="system_events")
    op.drop_index("ix_system_events_action_occurred", table_name="system_events")
    op.drop_index("ix_system_events_project_occurred", table_name="system_events")
    op.drop_index("ix_system_events_actor_occurred", table_name="system_events")
    op.drop_index("ix_system_events_kind_occurred", table_name="system_events")
    op.drop_index("ix_system_events_occurred_at", table_name="system_events")
    op.drop_table("system_events")
