"""assist_models.xal_type：官方预设推理类型提示

Revision ID: 20261208_0046
Revises: 20261208_0045
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261208_0046"
down_revision: Union[str, None] = "20261208_0045"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = (
    "X-AnyLabeling 模型类型提示（如 yolov8、yolov10、segment_anything_2）；"
    "预设安装写入；upload/ml_model 可空，推理可按张量形状推断；非主键/索引/外键"
)

_TABLE = (
    "平台级 AI 辅助模型目录：标注台可选用的 detect/segment 权重条目，与项目 ml_models 分离。"
    "主键：id。"
    "索引：slug 唯一；kind；enabled；source；ml_model_id；"
    "部分唯一索引 uq_assist_models_kind_default(kind) WHERE is_default AND is_deleted = 0；"
    "关系：ml_model_id 逻辑对应 ml_models.id，无数据库外键。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.add_column(
        "assist_models",
        sa.Column("xal_type", sa.String(length=64), nullable=True, comment=_COL),
    )
    op.execute(sa.text(f"COMMENT ON COLUMN assist_models.xal_type IS '{_COL}'"))
    op.execute(sa.text(f"COMMENT ON TABLE assist_models IS '{_TABLE}'"))


def downgrade() -> None:
    op.drop_column("assist_models", "xal_type")
