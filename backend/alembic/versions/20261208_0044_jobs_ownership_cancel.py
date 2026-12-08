"""jobs：project_id / created_by / cancel_requested

Revision ID: 20261208_0044
Revises: 20261208_0043
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261208_0044"
down_revision: Union[str, None] = "20261208_0043"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_TABLE = (
    "后台任务队列与状态；JOB_BACKEND=pg 时消费者按本表抢锁。"
    "主键：id。"
    "索引：job_type、status、lease_until、project_id。"
    "关系：frame_extract_jobs.job_id、dataset_imports.job_id、ingest_runs.job_id "
    "指向本表，ON DELETE SET NULL。"
    "project_id / created_by 为工作区归属（逻辑对应 projects / users，无数据库外键）；"
    "cancel_requested 供 running 协作取消。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            nullable=True,
            comment="所属项目；工作区列表按此筛选；索引；无数据库外键",
        ),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "created_by",
            sa.String(64),
            nullable=True,
            comment="发起人 users.id 字符串；无数据库外键",
        ),
    )
    op.add_column(
        "jobs",
        sa.Column(
            "cancel_requested",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment="running 时协作取消请求；pending 取消直接写 status=cancelled",
        ),
    )
    op.create_index("ix_jobs_project_id", "jobs", ["project_id"])
    op.execute(f"COMMENT ON TABLE jobs IS '{_TABLE}'")


def downgrade() -> None:
    op.drop_index("ix_jobs_project_id", table_name="jobs")
    op.drop_column("jobs", "cancel_requested")
    op.drop_column("jobs", "created_by")
    op.drop_column("jobs", "project_id")
