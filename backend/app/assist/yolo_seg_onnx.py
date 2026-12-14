"""YOLO-seg ONNX：检测框 + 可选多边形（proto 掩膜）。"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from app.assist.base import DetectBox
from app.assist.coco80 import COCO80
from app.assist.yolo_onnx import (
    _letterbox,
    _nms,
    _ort_session,
    _xywh_center_to_xyxy,
)
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.yolo_seg")


class YoloSegInstance:
    """分割实例：框必有，多边形可选。"""

    __slots__ = ("box", "polygon")

    def __init__(self, box: DetectBox, polygon: list[list[float]] | None = None):
        self.box = box
        self.polygon = polygon


def _process_mask(
    proto: np.ndarray,
    masks_in: np.ndarray,
    bboxes: np.ndarray,
    shape_hw: tuple[int, int],
) -> list[np.ndarray]:
    """Ultralytics 风格：masks_in @ proto → 上采样到原图。"""
    c, mh, mw = proto.shape
    masks = masks_in @ proto.reshape(c, -1)
    masks = masks.reshape(-1, mh, mw)
    out: list[np.ndarray] = []
    h0, w0 = shape_hw
    for i, mask in enumerate(masks):
        m = cv2.resize(mask, (w0, h0), interpolation=cv2.INTER_LINEAR)
        x1, y1, x2, y2 = bboxes[i].astype(int)
        x1, y1 = max(0, x1), max(0, y1)
        x2, y2 = min(w0, x2), min(h0, y2)
        crop = np.zeros_like(m)
        if x2 > x1 and y2 > y1:
            crop[y1:y2, x1:x2] = m[y1:y2, x1:x2]
        out.append(crop)
    return out


def _mask_to_polygon(mask: np.ndarray, epsilon: float = 0.002) -> list[list[float]] | None:
    m = (mask > 0.0).astype(np.uint8) * 255
    contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) < 4:
        return None
    eps = epsilon * cv2.arcLength(contour, True)
    approx = cv2.approxPolyDP(contour, eps, True).reshape(-1, 2)
    if len(approx) < 3:
        return None
    return [[float(p[0]), float(p[1])] for p in approx]


class YoloSegOnnxDetector:
    def __init__(
        self,
        model_path: Path,
        model_id: str | None = None,
        *,
        xal_type: str | None = None,
    ):
        self.model_id = model_id or model_path.stem
        self.xal_type = (xal_type or "").strip() or "yolov8_seg"
        self.class_names = list(COCO80)
        self._session = _ort_session(model_path)
        inp = self._session.get_inputs()[0]
        self.input_name = inp.name
        shape = inp.shape
        self.input_h = int(shape[2]) if isinstance(shape[2], int) else 640
        self.input_w = int(shape[3]) if isinstance(shape[3], int) else 640
        logger.info(
            "yolo_seg_onnx_loaded model_id=%s xal_type=%s",
            self.model_id,
            self.xal_type,
        )

    def predict_instances(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
        want_polygon: bool = False,
    ) -> list[YoloSegInstance]:
        if image_bgr is None or image_bgr.size == 0:
            return []
        img0 = image_bgr
        img, r, (dw, dh) = _letterbox(img0, (self.input_h, self.input_w))
        blob = img[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
        blob = np.ascontiguousarray(blob[None])
        try:
            outs = self._session.run(None, {self.input_name: blob})
        except Exception as e:
            logger.exception("yolo_seg_infer_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"YOLO-seg 推理失败：{e}") from e

        pred = outs[0]
        if pred.ndim == 3:
            pred = pred[0]
        # (C, N) → (N, C)：通道维通常 ≥ 84
        if pred.shape[0] >= 84 and pred.shape[0] > pred.shape[1]:
            pred = pred.T
        elif pred.shape[0] < pred.shape[1] and pred.shape[0] <= 200:
            pred = pred.T
        # Ultralytics seg: 4 + nc + nm
        nc = len(self.class_names)
        if pred.shape[-1] < 4 + 1:
            raise ValidationAppError(
                f"YOLO-seg 输出通道不足：shape={pred.shape}"
            )
        if pred.shape[-1] < 4 + nc + 1:
            # 自定义 nc：末尾 32 为 mask coeffs
            nm = 32
            nc = pred.shape[-1] - 4 - nm
            if nc < 1:
                raise ValidationAppError(
                    f"YOLO-seg 输出通道不足：shape={pred.shape}"
                )
        else:
            nm = pred.shape[-1] - 4 - nc
            if nm < 1:
                nm = 32
                nc = pred.shape[-1] - 4 - nm

        boxes_xywh = pred[:, :4]
        cls_scores = pred[:, 4 : 4 + nc]
        mask_coef = pred[:, 4 + nc :]
        cls_ids = cls_scores.argmax(axis=1)
        scores = cls_scores.max(axis=1)
        keep_m = scores >= conf
        boxes_xywh = boxes_xywh[keep_m]
        scores = scores[keep_m]
        cls_ids = cls_ids[keep_m]
        mask_coef = mask_coef[keep_m]
        if len(scores) == 0:
            return []
        boxes = _xywh_center_to_xyxy(boxes_xywh)
        keep = _nms(boxes, scores, iou)
        boxes = boxes[keep]
        scores = scores[keep]
        cls_ids = cls_ids[keep]
        mask_coef = mask_coef[keep]

        boxes = boxes.astype(np.float32).copy()
        boxes[:, [0, 2]] -= dw
        boxes[:, [1, 3]] -= dh
        boxes /= r
        h0, w0 = img0.shape[:2]
        boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, w0)
        boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, h0)

        polygons: list[list[list[float]] | None] = [None] * len(boxes)
        if want_polygon and len(outs) > 1:
            proto = outs[1]
            if proto.ndim == 4:
                proto = proto[0]
            try:
                masks = _process_mask(proto, mask_coef, boxes, (h0, w0))
                polygons = [_mask_to_polygon(m) for m in masks]
            except Exception:
                logger.exception(
                    "yolo_seg_mask_failed model_id=%s；回退外接框",
                    self.model_id,
                )

        instances: list[YoloSegInstance] = []
        for i in range(len(boxes)):
            ci = int(cls_ids[i])
            name = (
                self.class_names[ci]
                if 0 <= ci < len(self.class_names)
                else f"class_{ci}"
            )
            b = boxes[i]
            box = DetectBox(
                xyxy=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
                score=float(scores[i]),
                class_name=name,
                class_index=ci,
            )
            instances.append(YoloSegInstance(box, polygons[i]))
        return instances

    def predict(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
        prompt: str | None = None,
    ) -> list[DetectBox]:
        del prompt
        return [
            i.box
            for i in self.predict_instances(
                image_bgr, conf=conf, iou=iou, want_polygon=False
            )
        ]
