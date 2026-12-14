"""YOLO-obb ONNX：cx,cy,w,h + classes + angle(rad) → LabelTrace obb（角度度）。"""

from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path

import cv2
import numpy as np

from app.assist.dota15 import DOTA15
from app.assist.yolo_onnx import _letterbox, _ort_session
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.yolo_obb")


@dataclass
class ObbBox:
    cx: float
    cy: float
    w: float
    h: float
    angle_deg: float
    score: float
    class_name: str
    class_index: int


def _rotated_nms(
    boxes_xywha: np.ndarray, scores: np.ndarray, iou_thres: float
) -> list[int]:
    """boxes: (N,5) cx,cy,w,h,angle_deg。"""
    if len(boxes_xywha) == 0:
        return []
    try:
        rotated = [
            ((float(b[0]), float(b[1])), (float(b[2]), float(b[3])), float(b[4]))
            for b in boxes_xywha
        ]
        idx = cv2.dnn.NMSBoxesRotated(
            rotated, scores.tolist(), score_threshold=0.0, nms_threshold=iou_thres
        )
        if idx is None or len(idx) == 0:
            return []
        return [int(i) for i in np.array(idx).reshape(-1)]
    except Exception:
        logger.exception("obb_nms_rotated_failed；回退按分数截断")
        order = scores.argsort()[::-1][:100]
        return [int(i) for i in order]


class YoloObbOnnxDetector:
    def __init__(
        self,
        model_path: Path,
        model_id: str | None = None,
        *,
        xal_type: str | None = None,
    ):
        self.model_id = model_id or model_path.stem
        self.xal_type = (xal_type or "").strip() or "yolov8_obb"
        self.class_names = list(DOTA15)
        self._session = _ort_session(model_path)
        inp = self._session.get_inputs()[0]
        self.input_name = inp.name
        shape = inp.shape
        self.input_h = int(shape[2]) if isinstance(shape[2], int) else 640
        self.input_w = int(shape[3]) if isinstance(shape[3], int) else 640
        logger.info(
            "yolo_obb_onnx_loaded model_id=%s xal_type=%s",
            self.model_id,
            self.xal_type,
        )

    def predict_obb(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
    ) -> list[ObbBox]:
        if image_bgr is None or image_bgr.size == 0:
            return []
        img0 = image_bgr
        img, r, (dw, dh) = _letterbox(img0, (self.input_h, self.input_w))
        blob = img[:, :, ::-1].transpose(2, 0, 1).astype(np.float32) / 255.0
        blob = np.ascontiguousarray(blob[None])
        try:
            outs = self._session.run(None, {self.input_name: blob})
        except Exception as e:
            logger.exception("yolo_obb_infer_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"YOLO-obb 推理失败：{e}") from e

        pred = outs[0]
        if pred.ndim == 3:
            pred = pred[0]
        # (C,N) → (N,C)
        if pred.shape[0] < pred.shape[1] and pred.shape[0] <= 200:
            pred = pred.T
        elif pred.shape[0] >= 5 and pred.shape[0] > pred.shape[1]:
            pred = pred.T
        if pred.ndim != 2 or pred.shape[-1] < 6:
            raise ValidationAppError(
                f"YOLO-obb 输出布局无法识别：shape={getattr(outs[0], 'shape', None)}"
            )

        # 末维 = 4 + nc + 1(angle)
        nc = pred.shape[-1] - 5
        if nc < 1:
            raise ValidationAppError(f"YOLO-obb 类别维无效：shape={pred.shape}")
        if nc != len(self.class_names):
            # 自定义 nc：用 class_i
            self.class_names = [f"class_{i}" for i in range(nc)]

        boxes_xywh = pred[:, :4]
        cls_scores = pred[:, 4 : 4 + nc]
        angles = pred[:, 4 + nc]
        cls_ids = cls_scores.argmax(axis=1)
        scores = cls_scores.max(axis=1)
        mask = scores >= conf
        boxes_xywh = boxes_xywh[mask]
        scores = scores[mask]
        cls_ids = cls_ids[mask]
        angles = angles[mask]
        if len(scores) == 0:
            return []

        # letterbox 逆变换（xywh）
        boxes_xywh = boxes_xywh.astype(np.float32).copy()
        boxes_xywh[:, 0] -= dw
        boxes_xywh[:, 1] -= dh
        boxes_xywh[:, :4] /= r
        h0, w0 = img0.shape[:2]
        boxes_xywh[:, 0] = boxes_xywh[:, 0].clip(0, w0)
        boxes_xywh[:, 1] = boxes_xywh[:, 1].clip(0, h0)
        boxes_xywh[:, 2] = boxes_xywh[:, 2].clip(1, w0)
        boxes_xywh[:, 3] = boxes_xywh[:, 3].clip(1, h0)

        # Ultralytics angle 为弧度 → 度
        angles_deg = np.degrees(angles.astype(np.float64))
        nms_in = np.concatenate(
            [boxes_xywh, angles_deg.reshape(-1, 1)], axis=1
        )
        keep = _rotated_nms(nms_in, scores, iou)
        out: list[ObbBox] = []
        for i in keep:
            ci = int(cls_ids[i])
            name = (
                self.class_names[ci]
                if 0 <= ci < len(self.class_names)
                else f"class_{ci}"
            )
            b = boxes_xywh[i]
            out.append(
                ObbBox(
                    cx=float(b[0]),
                    cy=float(b[1]),
                    w=float(b[2]),
                    h=float(b[3]),
                    angle_deg=float(angles_deg[i]),
                    score=float(scores[i]),
                    class_name=name,
                    class_index=ci,
                )
            )
        return out

    def predict(
        self, image_bgr, *, conf: float = 0.25, iou: float = 0.45, prompt: str | None = None
    ):
        """AssistDetector 协议：无轴对齐框时返回空（走 predict_obb）。"""
        del prompt, image_bgr, conf, iou
        return []
