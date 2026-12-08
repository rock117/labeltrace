"""按权重后缀选择 YOLO 检测后端（.pt → Ultralytics，.onnx → ORT）。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.assist.base import AssistDetector
from app.assist.weights import detect_weight_path
from app.assist.yolo_onnx import YoloOnnxDetector, reset_yolo_detector_cache
from app.assist.yolo_pt import YoloPtDetector, reset_yolo_pt_cache
from app.core.config import get_settings
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.detector")


@lru_cache(maxsize=4)
def _load_detector(path_str: str, suffix: str, model_id: str) -> AssistDetector:
    path = Path(path_str)
    if not path.is_file() or path.stat().st_size <= 0:
        logger.error("assist_detect_weight_missing path=%s model_id=%s", path, model_id)
        raise ValidationAppError(f"AI 辅助检测权重不存在：{path}")
    if suffix in (".pt", ".pth"):
        return YoloPtDetector(path, model_id=model_id)
    return YoloOnnxDetector(model_path=path, model_id=model_id)


def get_assist_detector(
    *,
    weight_path: Path | None = None,
    model_id: str | None = None,
) -> AssistDetector:
    """
    加载检测器。缓存 key = (path, suffix, model_id)，换模型不串权重。
    未传 path 时回退 ENV 解析。
    """
    if weight_path is None:
        path = detect_weight_path()
        mid = model_id or get_settings().assist_detect_model_id
    else:
        path = Path(weight_path)
        mid = model_id or path.stem
    suffix = path.suffix.lower()
    logger.debug(
        "assist_detector_resolve path=%s suffix=%s model_id=%s", path, suffix, mid
    )
    return _load_detector(str(path.resolve()), suffix, mid)


def reset_assist_detector_cache() -> None:
    _load_detector.cache_clear()
    reset_yolo_detector_cache()
    reset_yolo_pt_cache()
