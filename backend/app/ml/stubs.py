"""local / HTTP JSON 占位：接口已定，实现未落地。"""

from __future__ import annotations

from typing import Any

from app.core.errors import ValidationAppError
from app.ml.base import (
    InferContext,
    InferProvider,
    InferResult,
    TrainContext,
    TrainProvider,
    TrainResult,
)


class LocalTrainProvider(TrainProvider):
    provider_id = "local"

    def run(self, ctx: TrainContext) -> TrainResult:
        raise ValidationAppError(
            "训练 Provider「local」尚未实现；请使用 mock，或等待本机训练接入"
        )


class LocalInferProvider(InferProvider):
    provider_id = "local"

    def run(self, ctx: InferContext, assets: list[dict[str, Any]]) -> InferResult:
        raise ValidationAppError(
            "推测 Provider「local」尚未实现；请使用 mock，或等待本机推测接入"
        )


class HttpJsonTrainProvider(TrainProvider):
    """可复用驱动占位；实例的 provider_id 为具名集成 id。"""

    def __init__(self, provider_id: str) -> None:
        self.provider_id = provider_id

    def run(self, ctx: TrainContext) -> TrainResult:
        raise ValidationAppError(
            f"训练 Provider「{self.provider_id}」（http_json）尚未实现；"
            "契约见 docs/guides/Train-Infer-HTTP-JSON接口.md"
        )


class HttpJsonInferProvider(InferProvider):
    def __init__(self, provider_id: str) -> None:
        self.provider_id = provider_id

    def run(self, ctx: InferContext, assets: list[dict[str, Any]]) -> InferResult:
        raise ValidationAppError(
            f"推测 Provider「{self.provider_id}」（http_json）尚未实现；"
            "契约见 docs/guides/Train-Infer-HTTP-JSON接口.md"
        )
