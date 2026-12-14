"""YOLO-cls / 图像分类 ONNX：输出 (1, nc) logits 或概率。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app.assist.imagenet1000 import IMAGENET1000
from app.assist.yolo_onnx import _ort_session
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.yolo_cls")


def _names_from_onnx_meta(session) -> list[str]:
    """Ultralytics 导出常把 names 写进 custom_metadata_map。"""
    try:
        meta = session.get_modelmeta().custom_metadata_map or {}
    except Exception:
        logger.warning("yolo_cls_meta_read_failed", exc_info=True)
        return []
    raw = meta.get("names") or meta.get("CLASSES") or ""
    if not raw:
        return []
    try:
        import ast
        import json

        parsed = None
        try:
            parsed = json.loads(raw)
        except (TypeError, ValueError, json.JSONDecodeError):
            parsed = ast.literal_eval(raw)
        if isinstance(parsed, dict):
            return [str(parsed[k]) for k in sorted(parsed, key=lambda x: int(x))]
        if isinstance(parsed, (list, tuple)):
            return [str(x) for x in parsed]
    except Exception:
        logger.warning("yolo_cls_meta_parse_failed raw=%r", raw[:200], exc_info=True)
    return []


def _is_placeholder_names(names: list[str]) -> bool:
    """形如 class_0 / class_1 … 的占位名视为无效（常见于无元数据 ONNX 首次推理）。"""
    if not names:
        return True
    sample = min(8, len(names))
    return all(names[i] == f"class_{i}" for i in range(sample))


def resolve_cls_class_names(
    names: list[str] | None,
    num_classes: int,
) -> list[str]:
    """优先用传入/ONNX 元数据；1000 类缺名时回退 ImageNet-1k；否则 class_{i}。"""
    if names and len(names) == num_classes and not _is_placeholder_names(names):
        return list(names)
    if num_classes == len(IMAGENET1000):
        logger.info(
            "yolo_cls_names_fallback imagenet1000 nc=%s had=%s",
            num_classes,
            len(names or []),
        )
        return list(IMAGENET1000)
    return [f"class_{i}" for i in range(num_classes)]


def _classify_crop_rgb(rgb: np.ndarray, size: int) -> np.ndarray:
    """Ultralytics classify：短边缩放到 size 再中心裁剪 size×size（非 letterbox）。"""
    h, w = rgb.shape[:2]
    if h <= 0 or w <= 0:
        return np.zeros((size, size, 3), dtype=np.uint8)
    if h < w:
        nh, nw = size, max(1, int(round(w * size / h)))
    else:
        nh, nw = max(1, int(round(h * size / w))), size
    resized = cv2.resize(rgb, (nw, nh), interpolation=cv2.INTER_LINEAR)
    top = max(0, (nh - size) // 2)
    left = max(0, (nw - size) // 2)
    crop = resized[top : top + size, left : left + size]
    if crop.shape[0] != size or crop.shape[1] != size:
        crop = cv2.resize(crop, (size, size), interpolation=cv2.INTER_LINEAR)
    return crop


@dataclass
class ClsPred:
    class_name: str
    class_index: int
    score: float


class YoloClsOnnxDetector:
    def __init__(
        self,
        model_path: Path,
        model_id: str | None = None,
        *,
        xal_type: str | None = None,
        class_names: list[str] | None = None,
    ):
        self.model_id = model_id or model_path.stem
        self.xal_type = (xal_type or "").strip() or "yolov8_cls"
        self.class_names = list(class_names) if class_names else []
        self._session = _ort_session(model_path)
        inp = self._session.get_inputs()[0]
        self.input_name = inp.name
        shape = inp.shape
        self.input_h = (
            int(shape[2]) if len(shape) > 2 and isinstance(shape[2], int) else 224
        )
        self.input_w = (
            int(shape[3]) if len(shape) > 3 and isinstance(shape[3], int) else 224
        )
        if not self.class_names:
            self.class_names = _names_from_onnx_meta(self._session)
        logger.info(
            "yolo_cls_onnx_loaded model_id=%s input=%sx%s xal_type=%s names=%s",
            self.model_id,
            self.input_w,
            self.input_h,
            self.xal_type,
            len(self.class_names) or "meta-empty",
        )

    def predict_cls(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.0,
        top_k: int = 5,
    ) -> list[ClsPred]:
        if image_bgr is None or image_bgr.size == 0:
            return []
        rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        if self.input_h == self.input_w:
            packed = _classify_crop_rgb(rgb, int(self.input_h))
        else:
            packed = cv2.resize(
                rgb, (self.input_w, self.input_h), interpolation=cv2.INTER_LINEAR
            )
        blob = packed.transpose(2, 0, 1).astype(np.float32) / 255.0
        blob = np.ascontiguousarray(blob[None])
        try:
            outs = self._session.run(None, {self.input_name: blob})
        except Exception as e:
            logger.exception("yolo_cls_infer_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"YOLO-cls 推理失败：{e}") from e
        logits = np.asarray(outs[0], dtype=np.float32).reshape(-1)
        if logits.size == 0:
            return []
        # softmax
        x = logits - logits.max()
        probs = np.exp(x) / np.exp(x).sum()
        self.class_names = resolve_cls_class_names(self.class_names, len(probs))
        k = max(1, min(top_k, len(probs)))
        idx = probs.argsort()[::-1][:k]
        out: list[ClsPred] = []
        for i in idx:
            s = float(probs[i])
            if s < conf:
                continue
            ci = int(i)
            out.append(
                ClsPred(
                    class_name=self.class_names[ci],
                    class_index=ci,
                    score=s,
                )
            )
        return out

    def predict(
        self, image_bgr, *, conf: float = 0.25, iou: float = 0.45, prompt: str | None = None
    ):
        del prompt
        del image_bgr, conf, iou
        return []
