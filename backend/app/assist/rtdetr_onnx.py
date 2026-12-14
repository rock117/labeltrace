"""RT-DETR / RT-DETRv2 ONNX 检测（参考 X-AnyLabeling rtdetr.py）。"""

from __future__ import annotations

from pathlib import Path

import cv2
import numpy as np

from app.assist.base import DetectBox
from app.assist.coco80 import COCO80
from app.services.assist_settings import effective_assist_config
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.rtdetr")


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


def _cxywh_to_xyxy(boxes: np.ndarray) -> np.ndarray:
    x, y, w, h = boxes.T
    return np.stack([x - w / 2, y - h / 2, x + w / 2, y + h / 2], axis=1)


class RtDetrOnnxDetector:
    def __init__(
        self,
        model_path: Path,
        model_id: str | None = None,
        *,
        xal_type: str | None = None,
    ):
        self.model_id = model_id or model_path.stem
        self.xal_type = (xal_type or "").strip() or "rtdetr"
        self.class_names = list(COCO80)
        self._session = _ort_session(model_path)
        inp = self._session.get_inputs()[0]
        self.input_name = inp.name
        shape = inp.shape
        h = shape[2] if isinstance(shape[2], int) else 640
        w = shape[3] if isinstance(shape[3], int) else 640
        self.input_h = int(h)
        self.input_w = int(w)
        logger.info(
            "rtdetr_onnx_loaded model_id=%s path=%s input=%sx%s xal_type=%s",
            self.model_id,
            model_path,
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
        del iou, prompt  # RT-DETR 端到端，无 NMS；闭集忽略 prompt
        if image_bgr is None or image_bgr.size == 0:
            return []
        # XAL 用 RGB；OpenCV 读入为 BGR
        image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        image_h, image_w = image.shape[:2]
        ratio_h = self.input_h / image_h
        ratio_w = self.input_w / image_w
        resized = cv2.resize(
            image,
            (0, 0),
            fx=ratio_w,
            fy=ratio_h,
            interpolation=cv2.INTER_LINEAR,
        )
        blob = resized.transpose(2, 0, 1).astype(np.float32) / 255.0
        blob = np.ascontiguousarray(blob[None])
        try:
            outs = self._session.run(None, {self.input_name: blob})
        except Exception as e:
            logger.exception("rtdetr_infer_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"RT-DETR 推理失败：{e}") from e
        det = outs[0]
        if det.ndim == 3:
            det = det[0]
        if det.ndim != 2 or det.shape[-1] < 5:
            logger.error(
                "rtdetr_bad_output shape=%s model_id=%s",
                getattr(outs[0], "shape", None),
                self.model_id,
            )
            raise ValidationAppError(
                f"RT-DETR 输出布局无法识别：shape={getattr(outs[0], 'shape', None)}"
            )
        boxes_raw, scores = det[:, :4], det[:, 4:]
        if scores.size == 0:
            return []
        # logits → sigmoid；已在 [0,1] 的概率输出跳过（允许 0）
        if float(np.max(np.abs(scores))) > 1.0 + 1e-6:
            scores = 1 / (1 + np.exp(-np.clip(scores, -50, 50)))
        boxes = _cxywh_to_xyxy(boxes_raw)
        max_scores = scores.max(axis=-1)
        mask = max_scores > conf
        boxes, scores = boxes[mask], scores[mask]
        if len(scores) == 0:
            return []
        cls_ids = scores.argmax(axis=-1)
        confs = scores.max(axis=-1)
        # 归一化框 → 像素
        x1 = np.floor(
            np.minimum(np.maximum(1, boxes[:, 0] * image_w), image_w - 1)
        )
        y1 = np.floor(
            np.minimum(np.maximum(1, boxes[:, 1] * image_h), image_h - 1)
        )
        x2 = np.ceil(
            np.minimum(np.maximum(1, boxes[:, 2] * image_w), image_w - 1)
        )
        y2 = np.ceil(
            np.minimum(np.maximum(1, boxes[:, 3] * image_h), image_h - 1)
        )
        out: list[DetectBox] = []
        for i in range(len(confs)):
            ci = int(cls_ids[i])
            name = (
                self.class_names[ci]
                if 0 <= ci < len(self.class_names)
                else f"class_{ci}"
            )
            out.append(
                DetectBox(
                    xyxy=(
                        float(x1[i]),
                        float(y1[i]),
                        float(x2[i]),
                        float(y2[i]),
                    ),
                    score=float(confs[i]),
                    class_name=name,
                    class_index=ci,
                )
            )
        return out
