"""assist_models：补充 segment 上传权重定位注释

Revision ID: 20261208_0043
Revises: 20261208_0042
Create Date: 2026-12-08
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op

revision: str = "20261208_0043"
down_revision: Union[str, None] = "20261208_0042"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_WEIGHT = (
    "权重定位：绝对路径，或相对 ASSIST_WEIGHTS_DIR 的文件名/stem；"
    "detect 为 .pt/.onnx 文件名；segment 为 SAM stem 或 *.encoder.onnx；"
    "upload 时 detect=原文件名，segment=*.encoder.onnx（decoder 同 Blob 目录约定）"
)
_STORAGE = (
    "upload/ml_model 时 BlobStore key；可空；"
    "segment upload 存 encoder key，decoder 为同目录 *.decoder.onnx"
)


def upgrade() -> None:
    op.execute(f"COMMENT ON COLUMN assist_models.weight_path IS '{_WEIGHT}'")
    op.execute(f"COMMENT ON COLUMN assist_models.storage_key IS '{_STORAGE}'")


def downgrade() -> None:
    op.execute(
        "COMMENT ON COLUMN assist_models.weight_path IS "
        "'权重定位：绝对路径，或相对 ASSIST_WEIGHTS_DIR 的文件名/stem；"
        "detect 为 .pt/.onnx 文件；segment 为 SAM stem（配 .encoder/.decoder.onnx）'"
    )
    op.execute(
        "COMMENT ON COLUMN assist_models.storage_key IS "
        "'upload/ml_model 时 BlobStore key；可空'"
    )
