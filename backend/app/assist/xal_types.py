"""辅助模型任务类型（写入 assist_models.xal_type，推理路由唯一依据）。"""

from __future__ import annotations

# kind=detect 时可选；值为库内权威字符串
DETECT_XAL_TYPES: dict[str, str] = {
    "yolo11": "检测框（YOLO）",
    "yolov8": "检测框（YOLOv8）",
    "yolo11_cls": "整图分类（YOLO-cls）",
    "yolov8_cls": "整图分类（YOLOv8-cls）",
    "yolo11_obb": "旋转框（YOLO-obb）",
    "yolov8_obb": "旋转框（YOLOv8-obb）",
    "yolo11_seg": "实例分割（YOLO-seg）",
    "yolov8_seg": "实例分割（YOLOv8-seg）",
    "rtdetr": "RT-DETR",
    "rtdetrv2": "RT-DETRv2",
    "grounding_dino": "开放词汇检测（GroundingDINO）",
    "wevisone_vl": "开放词汇检测（WeVisOne-VL 等外部 Runner）",
}

SEGMENT_XAL_TYPES: dict[str, str] = {
    "segment_anything_2": "SAM2 点选",
    "segment_anything": "SAM1 点选",
    "edge_sam": "EdgeSAM 点选",
}


def normalize_detect_xal_type(raw: str | None) -> str:
    from app.core.errors import ValidationAppError

    t = (raw or "").strip().lower()
    if not t:
        raise ValidationAppError(
            "请选择任务类型 xalType（如 yolo11 / yolo11_cls / yolo11_obb）"
        )
    if t not in DETECT_XAL_TYPES:
        raise ValidationAppError(
            "未知任务类型 "
            f"{raw!r}（可选: {', '.join(sorted(DETECT_XAL_TYPES))}）"
        )
    return t


def normalize_segment_xal_type(raw: str | None) -> str:
    from app.core.errors import ValidationAppError

    t = (raw or "").strip().lower() or "segment_anything_2"
    if t not in SEGMENT_XAL_TYPES:
        raise ValidationAppError(
            "未知分割类型 "
            f"{raw!r}（可选: {', '.join(sorted(SEGMENT_XAL_TYPES))}）"
        )
    return t
