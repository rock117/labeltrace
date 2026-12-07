"""Train / Infer 执行器抽象：领域层禁止 isinstance 具体实现。"""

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


@dataclass
class InferAssetPrediction:
    asset_id: UUID
    shapes: list[dict[str, Any]]


@dataclass
class InferResult:
    predictions: list[InferAssetPrediction]
    processed: int
    skipped: int


class TrainExecutor(ABC):
    executor_id: str

    @abstractmethod
    def run(self, ctx: TrainContext) -> TrainResult:
        """执行训练；可短阻塞（mock）。长任务未来可改 submit/poll。"""


class InferExecutor(ABC):
    executor_id: str

    @abstractmethod
    def run(self, ctx: InferContext, assets: list[dict[str, Any]]) -> InferResult:
        """assets 项至少含 id, media_kind, width?, height?。"""
