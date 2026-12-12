"""Train / Infer Provider 抽象（历史名 Executor）。

领域层禁止 isinstance 具体实现（同 BlobStore / AssistInferenceProvider）。
provider id = 集成身份（mock / local / 具名远程）；勿用笼统 http、external。
HTTP JSON 仅为可选 driver，见 docs/guides/Train-Infer-HTTP-JSON接口.md。
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from dataclasses import dataclass, field
from typing import Any
from uuid import UUID


@dataclass
class TrainArtifact:
    kind: str  # weights | log | other
    filename: str
    body: bytes
    content_type: str = "application/octet-stream"


@dataclass
class TrainResult:
    metrics: dict[str, Any]
    artifacts: list[TrainArtifact] = field(default_factory=list)


@dataclass
class TrainContext:
    run_id: UUID
    project_id: UUID
    version_id: UUID
    classes: list[dict[str, Any]]
    config: dict[str, Any]
    """含超参；远程选项读 config['provider_options']。"""
    provider_id: str = "mock"
    """与 Run.executor 冻结值一致（列名历史原因）。"""


@dataclass
class InferContext:
    run_id: UUID
    project_id: UUID
    model_id: UUID
    classes: list[dict[str, Any]]
    input_kind: str
    input_ref: dict[str, Any]
    config: dict[str, Any]
    max_assets: int = 100
    provider_id: str = "mock"


@dataclass
class InferAssetPrediction:
    asset_id: UUID
    shapes: list[dict[str, Any]]


@dataclass
class InferResult:
    predictions: list[InferAssetPrediction]
    processed: int
    skipped: int


class TrainProvider(ABC):
    """训练集成；Job 内调用 run()。远程实现可在内部 submit+poll。"""

    provider_id: str

    @abstractmethod
    def run(self, ctx: TrainContext) -> TrainResult:
        """执行训练并返回 metrics + 产物字节。"""


class InferProvider(ABC):
    """推测集成。"""

    provider_id: str

    @abstractmethod
    def run(self, ctx: InferContext, assets: list[dict[str, Any]]) -> InferResult:
        """assets 项至少含 id, media_kind, width?, height?, 以及 Facade 已准备的读图信息。"""


# 历史别名（勿再新增 Executor 命名）
TrainExecutor = TrainProvider
InferExecutor = InferProvider
