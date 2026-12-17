"""任务类型中文名；入队默认 name 与通知文案共用。"""

from __future__ import annotations

JOB_TYPE_LABELS: dict[str, str] = {
    "frame_extract": "抽帧",
    "server_ingest": "服务器入库",
    "yolo_import": "YOLO 导入",
    "ndjson_import": "NDJSON 导入",
    "yolo_export": "YOLO 导出",
    "model_train": "模型训练",
    "model_infer": "模型推测",
    "assist_batch": "批量自动标注",
    "assist_preset_install": "官方模型下载",
    "video_classify_sample": "视频分类采样",
    "echo": "回声（测试）",
}


def job_type_label(job_type: str) -> str:
    t = (job_type or "").strip()
    return JOB_TYPE_LABELS.get(t) or t or "任务"


def default_job_name(job_type: str, *, override: str | None = None) -> str:
    """新建任务显示名：显式 override 优先，否则类型中文名。"""
    raw = (override or "").strip()
    if raw:
        return raw[:256]
    return job_type_label(job_type)[:256]
