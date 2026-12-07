"""YOLOv8 ONNX 检测（参考 X-AnyLabeling __base__/yolo.py，精简 det 路径）。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.assist.base import DetectBox
from app.assist.coco80 import COCO80
from app.assist.weights import detect_weight_path
from app.core.config import get_settings
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.yolo")


def _ort_session(model_path: Path):
    try:
        import onnxruntime as ort
    except ImportError as e:
        raise ValidationAppError(
            "未安装 onnxruntime，无法运行 AI 检测辅助"
        ) from e
    device = get_settings().assist_ort_device.lower()
    providers = ["CPUExecutionProvider"]
    if device in ("cuda", "gpu"):
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ort.InferenceSession(str(model_path), providers=providers)


def _letterbox(
    im: np.ndarray, new_shape: tuple[int, int] = (640, 640)
) -> tuple[np.ndarray, float, tuple[float, float]]:
    shape = im.shape[:2]
    r = min(new_shape[0] / shape[0], new_shape[1] / shape[1])
    new_unpad = int(round(shape[1] * r)), int(round(shape[0] * r))
    dw = new_shape[1] - new_unpad[0]
    dh = new_shape[0] - new_unpad[1]
    dw /= 2
    dh /= 2
    if shape[::-1] != new_unpad:
        im = cv2.resize(im, new_unpad, interpolation=cv2.INTER_LINEAR)
    top, bottom = int(round(dh - 0.1)), int(round(dh + 0.1))
    left, right = int(round(dw - 0.1)), int(round(dw + 0.1))
    im = cv2.copyMakeBorder(
        im, top, bottom, left, right, cv2.BORDER_CONSTANT, value=(114, 114, 114)
    )
    return im, r, (dw, dh)


def _nms(boxes: np.ndarray, scores: np.ndarray, iou_thres: float) -> list[int]:
    if len(boxes) == 0:
        return []
    x1, y1, x2, y2 = boxes.T
    areas = (x2 - x1).clip(0) * (y2 - y1).clip(0)
    order = scores.argsort()[::-1]
    keep: list[int] = []
    while order.size > 0:
        i = int(order[0])
        keep.append(i)
        if order.size == 1:
            break
        xx1 = np.maximum(x1[i], x1[order[1:]])
        yy1 = np.maximum(y1[i], y1[order[1:]])
        xx2 = np.minimum(x2[i], x2[order[1:]])
        yy2 = np.minimum(y2[i], y2[order[1:]])
        inter = (xx2 - xx1).clip(0) * (yy2 - yy1).clip(0)
        iou = inter / (areas[i] + areas[order[1:]] - inter + 1e-6)
        order = order[1:][iou <= iou_thres]
    return keep


class YoloOnnxDetector:
    def __init__(self, model_path: Path | None = None, model_id: str | None = None):
        path = model_path or detect_weight_path()
        self.model_id = model_id or get_settings().assist_detect_model_id
        self.class_names = list(COCO80)
        self._session = _ort_session(path)
        inp = self._session.get_inputs()[0]
        shape = inp.shape
        self.input_name = inp.name
        h = shape[2] if isinstance(shape[2], int) else 640
        w = shape[3] if isinstance(shape[3], int) else 640
        self.input_h = int(h)
        self.input_w = int(w)
        logger.info(
            "yolo_onnx_loaded model_id=%s path=%s input=%sx%s",
            self.model_id,
            path,
            self.input_w,
            self.input_h,
        )

    def predict(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
    ) -> list[DetectBox]:
        if image_bgr is None or image_bgr.size == 0:
            return []
        img0 = image_bgr
        img, r, (dw, dh) = _letterbox(img0, (self.input_h, self.input_w))
        blob = img[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
        blob = np.ascontiguousarray(blob[None])
        try:
            outs = self._session.run(None, {self.input_name: blob})
        except Exception as e:
            logger.exception("yolo_onnx_infer_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"YOLO 推理失败：{e}") from e
        pred = outs[0]
        if pred.ndim == 3:
            pred = pred[0]
        # Ultralytics：(84|85, N) → 转成 (N, 84|85)
        if pred.ndim == 2 and pred.shape[0] in (84, 85):
            pred = pred.T
        elif pred.ndim != 2:
            pred = pred.reshape(-1, pred.shape[-1])
        if pred.shape[-1] < 6:
            return []
        boxes_xywh = pred[:, :4]
        cls_scores = pred[:, 4:]
        cls_ids = cls_scores.argmax(axis=1)
        scores = cls_scores.max(axis=1)
        mask = scores >= conf
        boxes_xywh = boxes_xywh[mask]
        scores = scores[mask]
        cls_ids = cls_ids[mask]
        if len(scores) == 0:
            return []
        # xywh center → xyxy in letterbox space
        x, y, w, h = boxes_xywh.T
        x1 = x - w / 2
        y1 = y - h / 2
        x2 = x + w / 2
        y2 = y + h / 2
        boxes = np.stack([x1, y1, x2, y2], axis=1)
        keep = _nms(boxes, scores, iou)
        boxes = boxes[keep]
        scores = scores[keep]
        cls_ids = cls_ids[keep]
        # undo letterbox
        boxes[:, [0, 2]] -= dw
        boxes[:, [1, 3]] -= dh
        boxes /= r
        h0, w0 = img0.shape[:2]
        boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, w0)
        boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, h0)
        out: list[DetectBox] = []
        for i in range(len(boxes)):
            ci = int(cls_ids[i])
            name = (
                self.class_names[ci]
                if 0 <= ci < len(self.class_names)
                else f"class_{ci}"
            )
            b = boxes[i]
            out.append(
                DetectBox(
                    xyxy=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
                    score=float(scores[i]),
                    class_name=name,
                    class_index=ci,
                )
            )
        return out


@lru_cache(maxsize=2)
def get_yolo_detector() -> YoloOnnxDetector:
    return YoloOnnxDetector()


def reset_yolo_detector_cache() -> None:
    get_yolo_detector.cache_clear()
