"""Assist 执行器抽象。"""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass
class DetectBox:
    xyxy: tuple[float, float, float, float]
    score: float
    class_name: str
    class_index: int


@dataclass
class SegmentResult:
    """mask 后处理得到的几何。"""

    kind: str  # rect | polygon
    bbox: list[float] | None = None
    points: list[list[float]] | None = None
    score: float | None = None


class AssistDetector(Protocol):
    model_id: str
    class_names: list[str]

    def predict(
        self,
        image_bgr: Any,
        *,
        conf: float,
        iou: float,
        prompt: str | None = None,
    ) -> list[DetectBox]: ...


class AssistSegmentor(Protocol):
    model_id: str

    def predict(
        self,
        image_bgr: Any,
        marks: list[dict[str, Any]],
        *,
        output: str,
        cache_key: str | None = None,
    ) -> list[SegmentResult]: ...
