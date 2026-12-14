"""AssistInferenceProvider：图 → 建议几何（绝对像素）。"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any, Protocol


@dataclass
class AssistProposal:
    """与建议 items 对齐的中间结构；classId 由 Facade 映射。"""

    type: str  # rect | polygon | obb | classification
    label_hint: str = ""
    score: float | None = None
    bbox: list[float] | None = None
    points: list[list[float]] | None = None
    cx: float | None = None
    cy: float | None = None
    w: float | None = None
    h: float | None = None
    angle: float | None = None
    class_id: str | None = None


@dataclass
class ProviderContext:
    """一次推理所需的模型侧配置（不含 DB Session）。"""

    provider_id: str
    kind: str  # detect | segment
    model_id: str
    display_name: str
    options: dict[str, Any] = field(default_factory=dict)
    xal_type: str | None = None
    detect_path: Any = None  # Path | None
    encoder_path: Any = None
    decoder_path: Any = None


class AssistInferenceProvider(Protocol):
    provider_id: str

    def detect(
        self,
        image_bgr: Any,
        *,
        conf: float,
        iou: float,
        enabled_types: list[str],
        prompt: str | None = None,
    ) -> list[AssistProposal]: ...

    def segment_click(
        self,
        image_bgr: Any,
        marks: list[dict[str, Any]],
        *,
        output: str,
        cache_key: str | None = None,
    ) -> list[AssistProposal]: ...
