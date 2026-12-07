"""Ultralytics YOLO .pt 检测（标注台 AI 辅助）。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

from app.assist.base import DetectBox
from app.assist.coco80 import COCO80
from app.core.config import get_settings
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.yolo_pt")


class YoloPtDetector:
    def __init__(self, model_path: Path, model_id: str | None = None):
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise ValidationAppError(
                "未安装 ultralytics/torch，无法加载 .pt 检测权重"
            ) from e
        if not model_path.is_file():
            raise ValidationAppError(f"检测权重不存在：{model_path}")
        self.model_id = model_id or model_path.stem
        self._path = model_path
        device = get_settings().assist_ort_device.lower()
        self._device = "cuda" if device in ("cuda", "gpu") else "cpu"
        try:
            self._model = YOLO(str(model_path))
            names = getattr(self._model, "names", None) or {}
            if isinstance(names, dict):
                self.class_names = [
                    str(names[i]) for i in sorted(names.keys(), key=lambda x: int(x))
                ]
            elif isinstance(names, (list, tuple)):
                self.class_names = [str(x) for x in names]
            else:
                self.class_names = list(COCO80)
        except Exception as e:
            logger.exception("yolo_pt_load_failed path=%s", model_path)
            raise ValidationAppError(f"加载 YOLO .pt 失败：{e}") from e
        logger.info(
            "yolo_pt_loaded model_id=%s path=%s device=%s classes=%s",
            self.model_id,
            model_path,
            self._device,
            len(self.class_names),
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
        try:
            results = self._model.predict(
                source=image_bgr,
                conf=conf,
                iou=iou,
                device=self._device,
                verbose=False,
            )
        except Exception as e:
            logger.exception("yolo_pt_infer_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"YOLO .pt 推理失败：{e}") from e
        out: list[DetectBox] = []
        if not results:
            return out
        r0 = results[0]
        boxes = getattr(r0, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return out
        xyxy = boxes.xyxy.cpu().numpy()
        scores = boxes.conf.cpu().numpy()
        cls_ids = boxes.cls.cpu().numpy().astype(int)
        for i in range(len(xyxy)):
            ci = int(cls_ids[i])
            name = (
                self.class_names[ci]
                if 0 <= ci < len(self.class_names)
                else f"class_{ci}"
            )
            b = xyxy[i]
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
def get_yolo_pt_detector(path_str: str) -> YoloPtDetector:
    return YoloPtDetector(Path(path_str))


def reset_yolo_pt_cache() -> None:
    get_yolo_pt_detector.cache_clear()
