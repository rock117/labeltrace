"""按权重后缀选择 YOLO 检测后端（.pt → Ultralytics，.onnx → ORT）。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.assist.base import AssistDetector
from app.assist.weights import detect_weight_path
from app.assist.yolo_onnx import YoloOnnxDetector, reset_yolo_detector_cache
from app.assist.yolo_pt import YoloPtDetector, reset_yolo_pt_cache
from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.detector")


@lru_cache(maxsize=2)
def _load_detector(path_str: str, suffix: str) -> AssistDetector:
    model_id = get_settings().assist_detect_model_id
    path = Path(path_str)
    if suffix in (".pt", ".pth"):
        return YoloPtDetector(path, model_id=model_id)
    return YoloOnnxDetector(model_path=path, model_id=model_id)


def get_assist_detector() -> AssistDetector:
    path = detect_weight_path()
    suffix = path.suffix.lower()
    logger.debug("assist_detector_resolve path=%s suffix=%s", path, suffix)
    return _load_detector(str(path), suffix)


def reset_assist_detector_cache() -> None:
    _load_detector.cache_clear()
    reset_yolo_detector_cache()
    reset_yolo_pt_cache()
