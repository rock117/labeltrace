"""assist_models.xal_type：上传必填的任务类型（推理路由依据）

Revision ID: 20261209_0049
Revises: 20261208_0048
Create Date: 2026-12-09
"""

from __future__ import annotations

from typing import Sequence, Union

import sqlalchemy as sa
from alembic import op

revision: str = "20261209_0049"
down_revision: Union[str, None] = "20261208_0048"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_COL = (
    "任务类型（推理路由权威字段）：如 yolo11 / yolo11_cls / yolo11_obb / yolo11_seg / "
    "rtdetr / segment_anything_2；上传与登记必须显式写入；禁止按文件名猜测；非主键/索引/外键"
)

_TABLE = (
    "平台级 AI 辅助模型目录：标注台可选用的 detect/segment 权重条目，与项目 ml_models 分离。"
    "主键：id。"
    "索引：slug 唯一；kind；enabled；source；ml_model_id；"
    "部分唯一索引 uq_assist_models_kind_default(kind) WHERE is_default AND is_deleted = 0；"
    "关系：ml_model_id 逻辑对应 ml_models.id，无数据库外键；"
    "xal_type 为任务类型（推理路由），上传必填。"
    "软删除：is_deleted 默认 0（索引），deleted_at、deleted_by 可空。"
)


def upgrade() -> None:
    op.execute(sa.text(f"COMMENT ON COLUMN assist_models.xal_type IS '{_COL}'"))
    op.execute(sa.text(f"COMMENT ON TABLE assist_models IS '{_TABLE}'"))


def downgrade() -> None:
    old = (
        "X-AnyLabeling 模型类型提示（如 yolov8、yolov10、segment_anything_2）；"
        "预设安装写入；upload/ml_model 可空，推理可按张量形状推断；非主键/索引/外键"
    )
    op.execute(sa.text(f"COMMENT ON COLUMN assist_models.xal_type IS '{old}'"))
