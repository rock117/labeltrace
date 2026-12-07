"""ml models, training_runs, inference_runs, prediction_items

Revision ID: 20261207_0035
Revises: 20261207_0034
Create Date: 2026-12-07
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "20261207_0035"
down_revision: Union[str, None] = "20261207_0034"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def upgrade() -> None:
    op.create_table(
        "training_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → projects.id，ON DELETE CASCADE；索引",
        ),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("dataset_versions.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → dataset_versions.id，ON DELETE CASCADE；索引",
        ),
        sa.Column(
            "dataset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("datasets.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → datasets.id，ON DELETE CASCADE；冗余便于列表；索引",
        ),
        sa.Column(
            "executor",
            sa.String(32),
            nullable=False,
            server_default="mock",
            comment="mock | local | external；创建时冻结",
        ),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="queued",
            comment="queued | running | succeeded | failed | cancelled；索引",
        ),
        sa.Column(
            "config",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="超参等配置快照",
        ),
        sa.Column("progress", postgresql.JSONB(), nullable=True, comment="进度摘要，可空"),
        sa.Column("metrics", postgresql.JSONB(), nullable=True, comment="成功后的指标，可空"),
        sa.Column("error_message", sa.Text(), nullable=True, comment="失败原因"),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="SET NULL"),
            nullable=True,
            comment="外键 → jobs.id，ON DELETE SET NULL；索引",
        ),
        sa.Column(
            "created_by",
            sa.String(64),
            nullable=False,
            comment="创建者 users.id 字符串；无数据库外键",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="创建时间",
        ),
        sa.Column(
            "finished_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="结束时间，可空",
        ),
        comment=(
            "数据集版本上的一次训练实验；成功后可登记 ml_models。"
            "主键：id。"
            "索引：project_id、version_id、job_id、status。"
            "关系：project_id → projects.id ON DELETE CASCADE；"
            "version_id → dataset_versions.id ON DELETE CASCADE；"
            "job_id → jobs.id ON DELETE SET NULL；"
            "created_by 逻辑对应用户 id（字符串），无数据库外键；"
            "被 ml_models.training_run_id 引用 ON DELETE SET NULL。"
        ),
    )
    op.create_index("ix_training_runs_project_id", "training_runs", ["project_id"])
    op.create_index("ix_training_runs_version_id", "training_runs", ["version_id"])
    op.create_index("ix_training_runs_dataset_id", "training_runs", ["dataset_id"])
    op.create_index("ix_training_runs_status", "training_runs", ["status"])
    op.create_index("ix_training_runs_job_id", "training_runs", ["job_id"])

    op.create_table(
        "ml_models",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → projects.id，ON DELETE CASCADE；索引",
        ),
        sa.Column("name", sa.String(256), nullable=False, comment="展示名称"),
        sa.Column("source", sa.String(32), nullable=False, comment="import | training"),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="ready",
            comment="ready | failed",
        ),
        sa.Column(
            "framework",
            sa.String(64),
            nullable=False,
            server_default="yolo",
            comment="框架标识，如 yolo",
        ),
        sa.Column(
            "format",
            sa.String(32),
            nullable=False,
            server_default="pt",
            comment="权重格式，如 pt",
        ),
        sa.Column(
            "version_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("dataset_versions.id", ondelete="SET NULL"),
            nullable=True,
            comment="外键 → dataset_versions.id，ON DELETE SET NULL；训练数据版本，可空",
        ),
        sa.Column(
            "training_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("training_runs.id", ondelete="SET NULL"),
            nullable=True,
            comment="外键 → training_runs.id，ON DELETE SET NULL；source=training 时有值",
        ),
        sa.Column(
            "classes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment="冻结类别 [{id,name},…]",
        ),
        sa.Column("metrics", postgresql.JSONB(), nullable=True, comment="指标快照，可空"),
        sa.Column("notes", sa.Text(), nullable=True, comment="备注，可空"),
        sa.Column(
            "created_by",
            sa.String(64),
            nullable=False,
            comment="创建者 users.id 字符串；无数据库外键",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="创建时间",
        ),
        comment=(
            "项目级模型注册表：外部导入或训练产物。"
            "主键：id。"
            "索引：project_id、training_run_id、version_id。"
            "关系：project_id → projects.id ON DELETE CASCADE；"
            "version_id → dataset_versions.id ON DELETE SET NULL；"
            "training_run_id → training_runs.id ON DELETE SET NULL；"
            "created_by 逻辑对应用户 id（字符串），无数据库外键；"
            "被 ml_model_files.model_id 引用 ON DELETE CASCADE。"
        ),
    )
    op.create_index("ix_ml_models_project_id", "ml_models", ["project_id"])
    op.create_index("ix_ml_models_version_id", "ml_models", ["version_id"])
    op.create_index("ix_ml_models_training_run_id", "ml_models", ["training_run_id"])

    op.create_table(
        "ml_model_files",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ml_models.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → ml_models.id，ON DELETE CASCADE；索引",
        ),
        sa.Column(
            "kind",
            sa.String(32),
            nullable=False,
            server_default="weights",
            comment="weights | log | other",
        ),
        sa.Column("filename", sa.String(512), nullable=False, comment="下载展示文件名"),
        sa.Column(
            "storage_backend", sa.String(32), nullable=False, comment="BlobStore backend id"
        ),
        sa.Column("storage_key", sa.String(1024), nullable=False, comment="BlobStore key"),
        sa.Column(
            "size_bytes",
            sa.BigInteger(),
            nullable=False,
            server_default="0",
            comment="字节数",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="创建时间",
        ),
        comment=(
            "模型文件（权重/日志等），二进制在 BlobStore。"
            "主键：id。"
            "索引：model_id。"
            "关系：model_id → ml_models.id ON DELETE CASCADE。"
        ),
    )
    op.create_index("ix_ml_model_files_model_id", "ml_model_files", ["model_id"])

    op.create_table(
        "inference_runs",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "project_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("projects.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → projects.id，ON DELETE CASCADE；索引",
        ),
        sa.Column(
            "model_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("ml_models.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → ml_models.id，ON DELETE CASCADE；索引",
        ),
        sa.Column(
            "executor",
            sa.String(32),
            nullable=False,
            server_default="mock",
            comment="mock | local | external；创建时冻结",
        ),
        sa.Column(
            "input_kind",
            sa.String(32),
            nullable=False,
            comment="library | dataset | assets",
        ),
        sa.Column(
            "input_ref",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="显式输入：library_id / dataset_id / asset_ids",
        ),
        sa.Column(
            "config",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'{}'::jsonb"),
            comment="conf/iou 等",
        ),
        sa.Column(
            "status",
            sa.String(32),
            nullable=False,
            server_default="queued",
            comment="queued | running | succeeded | failed | cancelled；索引",
        ),
        sa.Column("progress", postgresql.JSONB(), nullable=True, comment="进度摘要，可空"),
        sa.Column("error_message", sa.Text(), nullable=True, comment="失败原因"),
        sa.Column(
            "result_summary",
            postgresql.JSONB(),
            nullable=True,
            comment="如 processed/skipped 计数，可空",
        ),
        sa.Column(
            "job_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("jobs.id", ondelete="SET NULL"),
            nullable=True,
            comment="外键 → jobs.id，ON DELETE SET NULL；索引",
        ),
        sa.Column(
            "created_by",
            sa.String(64),
            nullable=False,
            comment="创建者 users.id 字符串；无数据库外键",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="创建时间",
        ),
        sa.Column(
            "finished_at",
            sa.DateTime(timezone=True),
            nullable=True,
            comment="结束时间，可空",
        ),
        comment=(
            "一次模型推测任务；输入来源显式声明，结果在 prediction_items。"
            "主键：id。"
            "索引：project_id、model_id、job_id、status。"
            "关系：project_id → projects.id ON DELETE CASCADE；"
            "model_id → ml_models.id ON DELETE CASCADE；"
            "job_id → jobs.id ON DELETE SET NULL；"
            "created_by 逻辑对应用户 id（字符串），无数据库外键；"
            "被 prediction_items.inference_run_id 引用 ON DELETE CASCADE。"
        ),
    )
    op.create_index("ix_inference_runs_project_id", "inference_runs", ["project_id"])
    op.create_index("ix_inference_runs_model_id", "inference_runs", ["model_id"])
    op.create_index("ix_inference_runs_status", "inference_runs", ["status"])
    op.create_index("ix_inference_runs_job_id", "inference_runs", ["job_id"])

    op.create_table(
        "prediction_items",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column(
            "inference_run_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("inference_runs.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → inference_runs.id，ON DELETE CASCADE；索引；唯一约束一部分",
        ),
        sa.Column(
            "asset_id",
            postgresql.UUID(as_uuid=True),
            sa.ForeignKey("assets.id", ondelete="CASCADE"),
            nullable=False,
            comment="外键 → assets.id，ON DELETE CASCADE；索引；唯一约束一部分",
        ),
        sa.Column(
            "shapes",
            postgresql.JSONB(),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
            comment="预测 shapes（含 type/classId/geometry/score?）",
        ),
        sa.Column(
            "created_at",
            sa.DateTime(timezone=True),
            server_default=sa.text("now()"),
            nullable=False,
            comment="写入时间",
        ),
        sa.UniqueConstraint(
            "inference_run_id", "asset_id", name="uq_prediction_run_asset"
        ),
        comment=(
            "推测 Run 下单张素材的预测结果（只读，不写工作区标注）。"
            "主键：id。"
            "索引：inference_run_id、asset_id；"
            "唯一约束 uq_prediction_run_asset(inference_run_id, asset_id)。"
            "关系：inference_run_id → inference_runs.id ON DELETE CASCADE；"
            "asset_id → assets.id ON DELETE CASCADE。"
        ),
    )
    op.create_index(
        "ix_prediction_items_inference_run_id",
        "prediction_items",
        ["inference_run_id"],
    )
    op.create_index("ix_prediction_items_asset_id", "prediction_items", ["asset_id"])


def downgrade() -> None:
    op.drop_table("prediction_items")
    op.drop_table("inference_runs")
    op.drop_table("ml_model_files")
    op.drop_table("ml_models")
    op.drop_table("training_runs")
