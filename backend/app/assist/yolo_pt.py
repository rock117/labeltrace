"""Ultralytics YOLO .pt：detect / seg / obb / classify（标注台 AI 辅助）。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

import numpy as np

from app.assist.base import DetectBox
from app.assist.coco80 import COCO80
from app.assist.yolo_cls_onnx import ClsPred
from app.assist.yolo_obb_onnx import ObbBox
from app.assist.yolo_seg_onnx import YoloSegInstance, _mask_to_polygon
from app.services.assist_settings import effective_assist_config
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.yolo_pt")


class YoloPtDetector:
    def __init__(
        self,
        model_path: Path,
        model_id: str | None = None,
        *,
        task_hint: str | None = None,
    ):
        try:
            from ultralytics import YOLO
        except ImportError as e:
            raise ValidationAppError(
                "未安装 ultralytics/torch，无法加载 .pt 检测权重"
            ) from e
        if not model_path.is_file():
            raise ValidationAppError(f"检测权重不存在：{model_path}")
        self.model_id = model_id or model_path.stem
        self.task_hint = task_hint or "yolo_pt"
        self._path = model_path
        device = effective_assist_config()["assist_ort_device"]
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
            "yolo_pt_loaded model_id=%s path=%s device=%s task_hint=%s classes=%s",
            self.model_id,
            model_path,
            self._device,
            self.task_hint,
            len(self.class_names),
        )

    def _name(self, ci: int) -> str:
        if 0 <= ci < len(self.class_names):
            return self.class_names[ci]
        return f"class_{ci}"

    def predict(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
        prompt: str | None = None,
    ) -> list[DetectBox]:
        del prompt  # 闭集检测忽略文本提示
        if self.task_hint in ("yolo_pt_obb", "yolo_pt_cls"):
            return []
        if self.task_hint == "yolo_pt_seg":
            return [
                inst.box
                for inst in self.predict_instances(
                    image_bgr, conf=conf, iou=iou, want_polygon=False
                )
            ]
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
            b = xyxy[i]
            out.append(
                DetectBox(
                    xyxy=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
                    score=float(scores[i]),
                    class_name=self._name(ci),
                    class_index=ci,
                )
            )
        return out

    def predict_instances(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
        want_polygon: bool = False,
    ) -> list[YoloSegInstance]:
        """YOLO-seg .pt：框 + 可选 mask→多边形。"""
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
            logger.exception("yolo_pt_seg_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"YOLO-seg .pt 推理失败：{e}") from e
        out: list[YoloSegInstance] = []
        if not results:
            return out
        r0 = results[0]
        boxes = getattr(r0, "boxes", None)
        if boxes is None or len(boxes) == 0:
            return out
        xyxy = boxes.xyxy.cpu().numpy()
        scores = boxes.conf.cpu().numpy()
        cls_ids = boxes.cls.cpu().numpy().astype(int)
        masks = getattr(r0, "masks", None)
        polygons: list[list[list[float]] | None] = [None] * len(xyxy)
        if want_polygon and masks is not None:
            try:
                # ultralytics: masks.data 为 (n,h,w)，已对齐原图或需 xy
                data = getattr(masks, "data", None)
                if data is not None:
                    arr = data.cpu().numpy()
                    for i in range(min(len(arr), len(xyxy))):
                        polygons[i] = _mask_to_polygon(arr[i])
                else:
                    xy = getattr(masks, "xy", None)
                    if xy is not None:
                        for i, pts in enumerate(xy):
                            if i >= len(polygons):
                                break
                            if pts is None or len(pts) < 3:
                                continue
                            polygons[i] = [
                                [float(p[0]), float(p[1])] for p in pts
                            ]
            except Exception:
                logger.exception(
                    "yolo_pt_seg_mask_failed model_id=%s；回退外接框",
                    self.model_id,
                )
                polygons = [None] * len(xyxy)
        for i in range(len(xyxy)):
            ci = int(cls_ids[i])
            b = xyxy[i]
            box = DetectBox(
                xyxy=(float(b[0]), float(b[1]), float(b[2]), float(b[3])),
                score=float(scores[i]),
                class_name=self._name(ci),
                class_index=ci,
            )
            out.append(YoloSegInstance(box, polygons[i]))
        return out

    def predict_obb(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
    ) -> list[ObbBox]:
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
            logger.exception("yolo_pt_obb_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"YOLO-obb .pt 推理失败：{e}") from e
        out: list[ObbBox] = []
        if not results:
            return out
        r0 = results[0]
        obb = getattr(r0, "obb", None)
        if obb is None or len(obb) == 0:
            return out
        # xywhr: cx,cy,w,h,angle(rad)
        xywhr = obb.xywhr.cpu().numpy()
        scores = obb.conf.cpu().numpy()
        cls_ids = obb.cls.cpu().numpy().astype(int)
        for i in range(len(xywhr)):
            ci = int(cls_ids[i])
            b = xywhr[i]
            out.append(
                ObbBox(
                    cx=float(b[0]),
                    cy=float(b[1]),
                    w=float(b[2]),
                    h=float(b[3]),
                    angle_deg=float(np.degrees(float(b[4]))),
                    score=float(scores[i]),
                    class_name=self._name(ci),
                    class_index=ci,
                )
            )
        return out

    def predict_cls(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.0,
        top_k: int = 5,
    ) -> list[ClsPred]:
        if image_bgr is None or image_bgr.size == 0:
            return []
        try:
            results = self._model.predict(
                source=image_bgr,
                device=self._device,
                verbose=False,
            )
        except Exception as e:
            logger.exception("yolo_pt_cls_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"YOLO-cls .pt 推理失败：{e}") from e
        if not results:
            return []
        r0 = results[0]
        probs = getattr(r0, "probs", None)
        if probs is None:
            return []
        top5 = probs.top5
        top5conf = probs.top5conf.cpu().numpy()
        out: list[ClsPred] = []
        for i, ci in enumerate(top5[:top_k]):
            s = float(top5conf[i])
            if s < conf:
                continue
            ci = int(ci)
            out.append(
                ClsPred(
                    class_name=self._name(ci),
                    class_index=ci,
                    score=s,
                )
            )
        return out


@lru_cache(maxsize=2)
def get_yolo_pt_detector(path_str: str) -> YoloPtDetector:
    return YoloPtDetector(Path(path_str))


def reset_yolo_pt_cache() -> None:
    get_yolo_pt_detector.cache_clear()
