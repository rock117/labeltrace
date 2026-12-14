"""assist_models.source 增加 external_runner

Revision ID: 20261214_0060
Revises: 20261214_0059
Create Date: 2026-12-14
"""

from __future__ import annotations

from typing import Sequence, Union

from alembic import op
from sqlalchemy import text

revision: str = "20261214_0060"
down_revision: Union[str, None] = "20261214_0059"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None

_SOURCE_COMMENT = (
    "权重/集成来源枚举（索引）："
    "upload | ml_model | preset | remote | external_runner；"
    "upload=后台上传；ml_model=项目模型库；preset=官方预设；"
    "remote=远程 HTTP（任意 base_url）；"
    "external_runner=外部 Runner（python_bin 起 sidecar，推理仍走 base_url）；"
    "已废弃 path，勿再写入"
)

_OPTS_COMMENT = (
    "Provider 配置 JSON：driver=http_json、base_url、timeout_s、"
    "api_key_env、remote_model_id；"
    "外部 Runner 另可含 python_bin、model_path、adapter、device、dtype"
    "（路径勿写死在代码；密钥只写 ENV 名）；可空"
)

_SOURCE_COMMENT_DOWN = (
    "权重/集成来源枚举（索引）：upload | ml_model | preset | remote；"
    "upload=后台上传；ml_model=项目模型库；preset=官方预设；"
    "remote=远程 HTTP（provider≠local）；已废弃 path，勿再写入"
)


def upgrade() -> None:
    op.execute(
        text("COMMENT ON COLUMN assist_models.source IS :c").bindparams(
            c=_SOURCE_COMMENT
        )
    )
    op.execute(
        text(
            "COMMENT ON COLUMN assist_models.provider_options IS :c"
        ).bindparams(c=_OPTS_COMMENT)
    )


def downgrade() -> None:
    op.execute(
        text("COMMENT ON COLUMN assist_models.source IS :c").bindparams(
            c=_SOURCE_COMMENT_DOWN
        )
    )
