"""local Provider：封装现有 ONNX / .pt 检测与 SAM 点选。"""

from __future__ import annotations

from typing import Any

from app.assist.detector import get_assist_detector
from app.assist.providers.base import AssistProposal, ProviderContext
from app.assist.segmentor import get_assist_segmentor
from app.assist.yolo_cls_onnx import YoloClsOnnxDetector
from app.assist.yolo_obb_onnx import YoloObbOnnxDetector
from app.assist.yolo_pt import YoloPtDetector
from app.assist.yolo_seg_onnx import YoloSegOnnxDetector
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.provider.local")


class LocalAssistProvider:
    provider_id = "local"

    def __init__(self, ctx: ProviderContext) -> None:
        self._ctx = ctx

    def detect(
        self,
        image_bgr: Any,
        *,
        conf: float,
        iou: float,
        enabled_types: list[str],
        prompt: str | None = None,
    ) -> list[AssistProposal]:
        if self._ctx.detect_path is None:
            raise ValidationAppError("本地检测模型缺少权重路径")
        detector = get_assist_detector(
            weight_path=self._ctx.detect_path,
            model_id=self._ctx.model_id,
            xal_type=self._ctx.xal_type,
        )
        prefer_polygon = "polygon" in enabled_types
        prefer_obb = "obb" in enabled_types

        if isinstance(detector, YoloSegOnnxDetector) or (
            isinstance(detector, YoloPtDetector)
            and detector.task_hint == "yolo_pt_seg"
        ):
            instances = detector.predict_instances(
                image_bgr, conf=conf, iou=iou, want_polygon=prefer_polygon
            )
            out: list[AssistProposal] = []
            for inst in instances:
                b = inst.box
                if prefer_polygon and getattr(inst, "polygon", None):
                    out.append(
                        AssistProposal(
                            type="polygon",
                            points=inst.polygon,
                            score=b.score,
                            label_hint=b.class_name or "",
                        )
                    )
                else:
                    out.append(
                        AssistProposal(
                            type="rect",
                            bbox=[b.xyxy[0], b.xyxy[1], b.xyxy[2], b.xyxy[3]],
                            score=b.score,
                            label_hint=b.class_name or "",
                        )
                    )
            return out

        if isinstance(detector, YoloObbOnnxDetector) or (
            isinstance(detector, YoloPtDetector)
            and detector.task_hint == "yolo_pt_obb"
        ):
            if not prefer_obb and "rect" not in enabled_types:
                raise ValidationAppError(
                    "YOLO-obb 建议需要数据集启用 obb（或 rect 以回退轴对齐框）"
                )
            obb_boxes = detector.predict_obb(image_bgr, conf=conf, iou=iou)
            out = []
            for b in obb_boxes:
                if prefer_obb:
                    out.append(
                        AssistProposal(
                            type="obb",
                            cx=b.cx,
                            cy=b.cy,
                            w=b.w,
                            h=b.h,
                            angle=b.angle_deg,
                            score=b.score,
                            label_hint=b.class_name or "",
                        )
                    )
                else:
                    hw, hh = b.w / 2.0, b.h / 2.0
                    out.append(
                        AssistProposal(
                            type="rect",
                            bbox=[b.cx - hw, b.cy - hh, b.cx + hw, b.cy + hh],
                            score=b.score,
                            label_hint=b.class_name or "",
                        )
                    )
            return out

        if isinstance(detector, YoloClsOnnxDetector) or (
            isinstance(detector, YoloPtDetector)
            and detector.task_hint == "yolo_pt_cls"
        ):
            if "classification" not in enabled_types:
                raise ValidationAppError(
                    "分类模型建议需要数据集启用 classification 标注类型"
                )
            preds = detector.predict_cls(image_bgr, conf=0.0, top_k=5)
            return [
                AssistProposal(
                    type="classification",
                    score=p.score,
                    label_hint=p.class_name or "",
                )
                for p in preds
            ]

        boxes = detector.predict(
            image_bgr, conf=conf, iou=iou, prompt=prompt
        )
        return [
            AssistProposal(
                type="rect",
                bbox=[b.xyxy[0], b.xyxy[1], b.xyxy[2], b.xyxy[3]],
                score=b.score,
                label_hint=b.class_name or "",
            )
            for b in boxes
        ]

    def segment_click(
        self,
        image_bgr: Any,
        marks: list[dict[str, Any]],
        *,
        output: str,
        cache_key: str | None = None,
    ) -> list[AssistProposal]:
        if self._ctx.encoder_path is None or self._ctx.decoder_path is None:
            raise ValidationAppError("本地分割模型缺少 encoder/decoder 路径")
        seg = get_assist_segmentor(
            encoder_path=self._ctx.encoder_path,
            decoder_path=self._ctx.decoder_path,
            model_id=self._ctx.model_id,
            xal_type=self._ctx.xal_type,
        )
        results = seg.predict(
            image_bgr,
            marks,
            output=output,
            cache_key=cache_key,
        )
        out: list[AssistProposal] = []
        for s in results:
            if s.kind == "polygon" and s.points:
                out.append(
                    AssistProposal(
                        type="polygon",
                        points=s.points,
                        score=s.score,
                        label_hint="",
                    )
                )
            else:
                out.append(
                    AssistProposal(
                        type="rect",
                        bbox=list(s.bbox) if s.bbox else None,
                        score=s.score,
                        label_hint="",
                    )
                )
        return out
