"""jobs.name：后台任务显示名

Revision ID: 20261214_0057
Revises: 20261213_0056
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261214_0057"
down_revision: Union[str, None] = "20261213_0056"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = "任务显示名；入队默认类型中文名，可覆盖；非主键/外键/索引"

_TABLE = (
    "后台任务队列与状态；JOB_BACKEND=pg 时消费者按本表抢锁。"
    "主键：id。"
    "索引：job_type、status、lease_until、project_id。"
    "关系：frame_extract_jobs.job_id、dataset_imports.job_id、ingest_runs.job_id "
    "指向本表，ON DELETE SET NULL。"
    "project_id / created_by 为工作区归属（逻辑对应 projects / users，无数据库外键）；"
    "name 为任务显示名（入队默认类型中文名，可覆盖）；"
    "cancel_requested 供 running 协作取消。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)

# 存量回填：与 app.jobs.labels.JOB_TYPE_LABELS 对齐
_BACKFILL = {
    "frame_extract": "抽帧",
    "server_ingest": "服务器入库",
    "yolo_import": "YOLO 导入",
    "ndjson_import": "NDJSON 导入",
    "yolo_export": "YOLO 导出",
    "model_train": "模型训练",
    "model_infer": "模型推测",
    "assist_batch": "批量预标",
    "assist_preset_install": "官方模型下载",
    "video_classify_sample": "视频分类采样",
    "echo": "回声（测试）",
}


def upgrade() -> None:
    op.add_column(
        "jobs",
        sa.Column(
            "name",
            sa.String(length=256),
            nullable=False,
            server_default="",
            comment=_COL,
        ),
    )
    for jt, label in _BACKFILL.items():
        op.execute(
            sa.text(
                "UPDATE jobs SET name = :label "
                "WHERE (name IS NULL OR name = '') AND job_type = :jt"
            ).bindparams(label=label, jt=jt)
        )
    op.execute(
        sa.text(
            "UPDATE jobs SET name = job_type "
            "WHERE name IS NULL OR name = ''"
        )
    )
    # 批量预标：若 result/payload 已有 dataset_name，名称补上数据集
    op.execute(
        sa.text(
            """
            UPDATE jobs
            SET name = '批量预标 · ' || COALESCE(
                NULLIF(result->>'dataset_name', ''),
                NULLIF(payload->>'dataset_name', ''),
                ''
            )
            WHERE job_type = 'assist_batch'
              AND (
                COALESCE(result->>'dataset_name', '') <> ''
                OR COALESCE(payload->>'dataset_name', '') <> ''
              )
              AND (name = '批量预标' OR name = '' OR name IS NULL)
            """
        )
    )
    op.execute(sa.text(f"COMMENT ON COLUMN jobs.name IS '{_COL}'"))
    op.execute(sa.text(f"COMMENT ON TABLE jobs IS '{_TABLE}'"))


def downgrade() -> None:
    op.drop_column("jobs", "name")
