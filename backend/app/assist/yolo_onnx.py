"""YOLO 系 ONNX 检测：按输出布局分支解码（参考 X-AnyLabeling __base__/yolo.py）。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any, Literal

import cv2
import numpy as np

from app.assist.base import DetectBox
from app.assist.coco80 import COCO80
from app.assist.weights import detect_weight_path
from app.services.assist_settings import effective_assist_config
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.yolo")

DecodeLayout = Literal["v8", "v5", "v10"]

# xal_type → 优先布局（与张量形状冲突时以形状为准，类型仅作提示）
_XAL_HINT: dict[str, DecodeLayout] = {
    "yolov5": "v5",
    "yolov6": "v5",
    "yolov7": "v5",
    "gold_yolo": "v5",
    "yolov8": "v8",
    "yolov9": "v8",
    "yolo11": "v8",
    "yolo12": "v8",
    "yolow": "v8",
    "yolov10": "v10",
    "doclayout_yolo": "v10",
    "yolo26": "v10",
}


def _ort_session(model_path: Path):
    try:
        import onnxruntime as ort
    except ImportError as e:
        raise ValidationAppError(
            "未安装 onnxruntime，无法运行 AI 检测辅助"
        ) from e
    device = effective_assist_config()["assist_ort_device"]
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


def _xywh_center_to_xyxy(boxes_xywh: np.ndarray) -> np.ndarray:
    x, y, w, h = boxes_xywh.T
    return np.stack([x - w / 2, y - h / 2, x + w / 2, y + h / 2], axis=1)


def detect_layout(
    pred: np.ndarray, *, xal_type: str | None = None
) -> DecodeLayout:
    """
    推断 ONNX 输出布局。
    - v8: (4+nc, N) 或已转置 (N, 4+nc) 且无独立 objectness（末维通常 84）
    - v5: (N, 5+nc) objectness + classes（末维通常 85）
    - v10: (N, 6) xyxy + score + class_id
    """
    hint = _XAL_HINT.get((xal_type or "").strip().lower()) if xal_type else None
    arr = pred
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2:
        raise ValidationAppError(
            f"YOLO ONNX 输出维数不支持：shape={getattr(pred, 'shape', None)}"
        )

    a, b = int(arr.shape[0]), int(arr.shape[1])
    # end2end：某一维为 6、另一维为候选数
    if (b == 6 and a <= 1000) or (a == 6 and b <= 1000 and b != 6):
        return "v10"
    if hint == "v10":
        return "v10"

    def _from_channels(c: int) -> DecodeLayout:
        if hint == "v5" or c == 85:
            return "v5"
        if hint == "v8" or c == 84:
            return "v8"
        # 自定义 nc：末维/通道维 ≥ 6 时，85 惯用 v5，其余偏 v8
        return "v5" if c == 85 else "v8"

    # 明确的 Ultralytics 通道数
    if a in (84, 85):
        return _from_channels(a)
    if b in (84, 85):
        return _from_channels(b)

    # (C, N) 通道在前且 N 明显更大
    if a < b and 4 <= a <= 200:
        return _from_channels(a)
    # (N, C)
    if b < a and 4 <= b <= 200:
        return _from_channels(b)
    if b >= 6:
        return _from_channels(b)

    raise ValidationAppError(
        f"无法识别 YOLO ONNX 输出布局：shape={arr.shape} xal_type={xal_type!r}"
    )


def _normalize_pred(pred: np.ndarray, layout: DecodeLayout) -> np.ndarray:
    """统一成 (N, C)。"""
    arr = pred
    if arr.ndim == 3:
        arr = arr[0]
    if arr.ndim != 2:
        raise ValidationAppError(f"YOLO 输出须为 2D/3D，实际 {arr.ndim}D")
    a, b = int(arr.shape[0]), int(arr.shape[1])
    if layout == "v10":
        # 要 (N, 6)
        if a == 6 and b != 6:
            arr = arr.T
        return arr
    # v5 / v8：通道维常为 84/85；也可能是自定义 nc 且通道在前
    channels_first = a in (84, 85) or (
        b not in (84, 85) and a < b and 4 <= a <= 200
    )
    if channels_first:
        arr = arr.T
    return arr


def decode_predictions(
    pred: np.ndarray,
    *,
    conf: float,
    iou: float,
    xal_type: str | None,
    class_names: list[str],
    letterbox_meta: tuple[float, float, float],
    img_hw: tuple[int, int],
) -> list[DetectBox]:
    """
    将 ORT 原始输出解码为 DetectBox。
    letterbox_meta = (r, dw, dh)
    """
    layout = detect_layout(pred, xal_type=xal_type)
    logger.debug(
        "yolo_decode_layout layout=%s shape=%s xal_type=%s",
        layout,
        getattr(pred, "shape", None),
        xal_type,
    )
    arr = _normalize_pred(pred, layout)
    if arr.size == 0:
        return []

    r, dw, dh = letterbox_meta
    h0, w0 = img_hw

    if layout == "v10":
        # [x1,y1,x2,y2,score,class]
        if arr.shape[-1] < 6:
            raise ValidationAppError(
                f"YOLOv10 输出末维须 ≥6，实际 shape={arr.shape}"
            )
        scores = arr[:, 4]
        cls_ids = arr[:, 5].astype(np.int64)
        boxes = arr[:, :4].astype(np.float32)
        mask = scores >= conf
        boxes, scores, cls_ids = boxes[mask], scores[mask], cls_ids[mask]
        # 已是 end2end，通常无需 NMS
    elif layout == "v5":
        if arr.shape[-1] < 6:
            raise ValidationAppError(
                f"YOLOv5 系输出末维须 ≥6，实际 shape={arr.shape}"
            )
        boxes_xywh = arr[:, :4]
        obj = arr[:, 4]
        cls_scores = arr[:, 5:]
        if cls_scores.size == 0:
            return []
        cls_ids = cls_scores.argmax(axis=1)
        scores = obj * cls_scores.max(axis=1)
        mask = scores >= conf
        boxes_xywh, scores, cls_ids = (
            boxes_xywh[mask],
            scores[mask],
            cls_ids[mask],
        )
        if len(scores) == 0:
            return []
        boxes = _xywh_center_to_xyxy(boxes_xywh)
        keep = _nms(boxes, scores, iou)
        boxes, scores, cls_ids = boxes[keep], scores[keep], cls_ids[keep]
    else:
        # v8：无 objectness，[cx,cy,w,h, cls...]
        if arr.shape[-1] < 5:
            raise ValidationAppError(
                f"YOLOv8 系输出末维须 ≥5，实际 shape={arr.shape}"
            )
        boxes_xywh = arr[:, :4]
        cls_scores = arr[:, 4:]
        cls_ids = cls_scores.argmax(axis=1)
        scores = cls_scores.max(axis=1)
        mask = scores >= conf
        boxes_xywh, scores, cls_ids = (
            boxes_xywh[mask],
            scores[mask],
            cls_ids[mask],
        )
        if len(scores) == 0:
            return []
        boxes = _xywh_center_to_xyxy(boxes_xywh)
        keep = _nms(boxes, scores, iou)
        boxes, scores, cls_ids = boxes[keep], scores[keep], cls_ids[keep]

    if len(scores) == 0:
        return []

    boxes = boxes.astype(np.float32).copy()
    boxes[:, [0, 2]] -= dw
    boxes[:, [1, 3]] -= dh
    boxes /= r
    boxes[:, [0, 2]] = boxes[:, [0, 2]].clip(0, w0)
    boxes[:, [1, 3]] = boxes[:, [1, 3]].clip(0, h0)

    out: list[DetectBox] = []
    for i in range(len(boxes)):
        ci = int(cls_ids[i])
        name = (
            class_names[ci]
            if 0 <= ci < len(class_names)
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


class YoloOnnxDetector:
    def __init__(
        self,
        model_path: Path | None = None,
        model_id: str | None = None,
        *,
        xal_type: str | None = None,
    ):
        path = model_path or detect_weight_path()
        self.model_id = model_id or effective_assist_config()["assist_detect_model_id"]
        self.xal_type = (xal_type or "").strip() or None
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
            "yolo_onnx_loaded model_id=%s path=%s input=%sx%s xal_type=%s",
            self.model_id,
            path,
            self.input_w,
            self.input_h,
            self.xal_type,
        )

    def predict(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
        prompt: str | None = None,
    ) -> list[DetectBox]:
        del prompt  # 闭集检测忽略文本提示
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
        try:
            return decode_predictions(
                pred,
                conf=conf,
                iou=iou,
                xal_type=self.xal_type,
                class_names=self.class_names,
                letterbox_meta=(r, dw, dh),
                img_hw=(img0.shape[0], img0.shape[1]),
            )
        except ValidationAppError:
            logger.exception(
                "yolo_onnx_decode_failed model_id=%s xal_type=%s shape=%s",
                self.model_id,
                self.xal_type,
                getattr(pred, "shape", None),
            )
            raise


@lru_cache(maxsize=4)
def get_yolo_detector(
    path_str: str = "",
    model_id: str = "",
    xal_type: str = "",
) -> YoloOnnxDetector:
    path = Path(path_str) if path_str else None
    return YoloOnnxDetector(
        path,
        model_id=model_id or None,
        xal_type=xal_type or None,
    )


def reset_yolo_detector_cache() -> None:
    get_yolo_detector.cache_clear()
