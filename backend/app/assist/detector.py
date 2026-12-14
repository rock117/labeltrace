"""按权重后缀与 xal_type 选择检测/分类/旋转框后端。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.assist.base import AssistDetector
from app.assist.grounding_dino_onnx import (
    GroundingDinoOnnxDetector,
    reset_grounding_dino_cache,
)
from app.assist.rtdetr_onnx import RtDetrOnnxDetector
from app.assist.yolo_cls_onnx import YoloClsOnnxDetector
from app.assist.yolo_obb_onnx import YoloObbOnnxDetector
from app.assist.yolo_onnx import YoloOnnxDetector, reset_yolo_detector_cache
from app.assist.yolo_pt import YoloPtDetector, reset_yolo_pt_cache
from app.assist.yolo_seg_onnx import YoloSegOnnxDetector
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.detector")

_RTDETR_TYPES = frozenset(
    {"rtdetr", "rtdetrv2", "u_rtdetr", "dfine", "rfdetr"}
)
_GROUNDING_TYPES = frozenset({"grounding_dino"})
_YOLO_SEG_TYPES = frozenset(
    {"yolov5_seg", "yolov8_seg", "yolo11_seg", "yolo26_seg"}
)
_YOLO_OBB_TYPES = frozenset(
    {"yolov5_obb", "yolov8_obb", "yolo11_obb", "yolo26_obb"}
)
_YOLO_CLS_TYPES = frozenset(
    {"yolov5_cls", "yolov8_cls", "yolo11_cls", "yolo26_cls", "internimage_cls"}
)


def _backend_kind(xal_type: str | None, suffix: str) -> str:
    xt = (xal_type or "").strip().lower()
    if suffix in (".pt", ".pth"):
        if xt in _YOLO_OBB_TYPES or xt.endswith("_obb"):
            return "yolo_pt_obb"
        if xt in _YOLO_CLS_TYPES or xt.endswith("_cls"):
            return "yolo_pt_cls"
        if xt in _YOLO_SEG_TYPES or (xt.endswith("_seg") and "track" not in xt):
            return "yolo_pt_seg"
        return "yolo_pt"
    if xt in _GROUNDING_TYPES:
        return "grounding_dino"
    if xt in _RTDETR_TYPES or xt.startswith("rtdetr"):
        return "rtdetr"
    if xt in _YOLO_SEG_TYPES or (xt.endswith("_seg") and "track" not in xt):
        return "yolo_seg"
    if xt in _YOLO_OBB_TYPES or (xt.endswith("_obb") and "track" not in xt):
        return "yolo_obb"
    if xt in _YOLO_CLS_TYPES or xt.endswith("_cls"):
        return "yolo_cls"
    return "yolo_onnx"


@lru_cache(maxsize=8)
def _load_detector(
    path_str: str, suffix: str, model_id: str, xal_type: str, kind: str
) -> AssistDetector:
    path = Path(path_str)
    if not path.is_file() or path.stat().st_size <= 0:
        logger.error("assist_detect_weight_missing path=%s model_id=%s", path, model_id)
        raise ValidationAppError(f"AI 辅助检测权重不存在：{path}")
    xt = xal_type or None
    if kind in ("yolo_pt", "yolo_pt_obb", "yolo_pt_cls", "yolo_pt_seg"):
        return YoloPtDetector(path, model_id=model_id, task_hint=kind)
    if kind == "grounding_dino":
        return GroundingDinoOnnxDetector(path, model_id=model_id, xal_type=xt)
    if kind == "rtdetr":
        return RtDetrOnnxDetector(path, model_id=model_id, xal_type=xt)
    if kind == "yolo_seg":
        return YoloSegOnnxDetector(path, model_id=model_id, xal_type=xt)
    if kind == "yolo_obb":
        return YoloObbOnnxDetector(path, model_id=model_id, xal_type=xt)
    if kind == "yolo_cls":
        return YoloClsOnnxDetector(path, model_id=model_id, xal_type=xt)
    return YoloOnnxDetector(model_path=path, model_id=model_id, xal_type=xt)


def get_assist_detector(
    *,
    weight_path: Path | None = None,
    model_id: str | None = None,
    xal_type: str | None = None,
) -> AssistDetector:
    if weight_path is None:
        raise ValidationAppError(
            "未指定检测权重路径；请先在后台「模型管理」启用检测模型"
        )
    path = Path(weight_path)
    mid = model_id or path.stem
    suffix = path.suffix.lower()
    xt = (xal_type or "").strip()
    # 路由只认目录字段 xal_type；勿按文件名猜测
    kind = _backend_kind(xt, suffix)
    logger.debug(
        "assist_detector_resolve path=%s suffix=%s model_id=%s xal_type=%s kind=%s",
        path,
        suffix,
        mid,
        xt or None,
        kind,
    )
    return _load_detector(str(path.resolve()), suffix, mid, xt, kind)


def reset_assist_detector_cache() -> None:
    _load_detector.cache_clear()
    reset_yolo_detector_cache()
    reset_yolo_pt_cache()
    reset_grounding_dino_cache()
