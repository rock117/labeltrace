"""jobs.pause_requested + status 含 paused

Revision ID: 20261214_0059
Revises: 20261214_0058
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0059"
down_revision: Union[str, None] = "20261214_0058"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_PAUSE_COL = (
    "running 时协作暂停请求；handler 在条目间隙收尾为 paused；"
    "与 cancel_requested 互斥优先取消"
)

_STATUS_COL = (
    "pending | running | paused | succeeded | failed | cancelled；索引。"
    "paused 可手动恢复续跑剩余；cancelled 为终态不可恢复"
)

_TABLE = (
    "后台任务队列与状态；JOB_BACKEND=pg 时消费者按本表抢锁。"
    "主键：id。"
    "索引：job_type、status、lease_until、project_id。"
    "关系：frame_extract_jobs.job_id、dataset_imports.job_id、ingest_runs.job_id "
    "指向本表，ON DELETE SET NULL。"
    "project_id / created_by 为工作区归属（逻辑对应 projects / users，无数据库外键）；"
    "name 为任务显示名（入队默认类型中文名，可覆盖）；"
    "cancel_requested / pause_requested 供 running 协作取消/暂停；"
    "paused 需手动恢复，进程挂掉（租约过期）对可恢复类型落 paused 不自动续跑。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column(
            "pause_requested",
            sa.Boolean(),
            nullable=False,
            server_default=sa.text("false"),
            comment=_PAUSE_COL,
        ),
    )
    op.execute(
        sa.text(f"COMMENT ON COLUMN jobs.pause_requested IS '{_PAUSE_COL}'")
    )
    op.execute(
        sa.text(f"COMMENT ON COLUMN jobs.status IS '{_STATUS_COL}'")
    )
    op.execute(sa.text(f"COMMENT ON TABLE jobs IS '{_TABLE}'"))


def downgrade() -> None:
    op.drop_column("jobs", "pause_requested")
