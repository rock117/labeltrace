"""YOLO-cls / 图像分类 ONNX：输出 (1, nc) logits 或概率。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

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
        self.input_h = int(shape[2]) if len(shape) > 2 and isinstance(shape[2], int) else 224
        self.input_w = int(shape[3]) if len(shape) > 3 and isinstance(shape[3], int) else 224
        if not self.class_names:
            self.class_names = _names_from_onnx_meta(self._session)
        logger.info(
            "yolo_cls_onnx_loaded model_id=%s input=%sx%s xal_type=%s",
            self.model_id,
            self.input_w,
            self.input_h,
            self.xal_type,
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
        resized = cv2.resize(
            rgb, (self.input_w, self.input_h), interpolation=cv2.INTER_LINEAR
        )
        blob = resized.transpose(2, 0, 1).astype(np.float32) / 255.0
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
        if not self.class_names or len(self.class_names) != len(probs):
            self.class_names = [f"class_{i}" for i in range(len(probs))]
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

    def predict(self, image_bgr, *, conf: float = 0.25, iou: float = 0.45):
        del image_bgr, conf, iou
        return []
