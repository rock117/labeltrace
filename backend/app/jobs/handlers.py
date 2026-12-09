"""任务类型 → 处理函数注册表。抽帧/导出在后续任务注册。"""

from collections.abc import Callable
from typing import Any
from uuid import UUID

JobHandler = Callable[[UUID, dict[str, Any]], dict[str, Any] | None]

_HANDLERS: dict[str, JobHandler] = {}


def register_handler(job_type: str, handler: JobHandler) -> None:
    _HANDLERS[job_type] = handler


def get_handler(job_type: str) -> JobHandler | None:
    return _HANDLERS.get(job_type)


def echo_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    """骨架用：立即成功并回显 payload。"""
    return {"echo": payload, "job_id": str(job_id)}


def frame_extract_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from uuid import UUID as _UUID

    from app.services.extract import run_frame_extract

    raw = payload.get("extract_job_id")
    if not raw:
        raise ValueError("frame_extract 缺少 extract_job_id")
    return run_frame_extract(_UUID(str(raw)))


def yolo_export_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from uuid import UUID as _UUID

    from app.services.export_yolo import run_yolo_export

    raw = payload.get("version_id")
    if not raw:
        raise ValueError("yolo_export 缺少 version_id")
    profile = str(payload.get("profile") or "detect")
    return run_yolo_export(_UUID(str(raw)), profile=profile)


def yolo_import_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from uuid import UUID as _UUID

    from app.services.import_yolo import run_dataset_import

    raw = payload.get("import_id")
    if not raw:
        raise ValueError("yolo_import 缺少 import_id")
    return run_dataset_import(_UUID(str(raw)))


def ndjson_import_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from uuid import UUID as _UUID

    from app.services.import_ndjson import run_ndjson_import

    raw = payload.get("import_id")
    if not raw:
        raise ValueError("ndjson_import 缺少 import_id")
    return run_ndjson_import(_UUID(str(raw)))


def server_ingest_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from uuid import UUID as _UUID

    from app.services.ingest import run_ingest

    raw = payload.get("ingest_id")
    if not raw:
        raise ValueError("server_ingest 缺少 ingest_id")
    return run_ingest(_UUID(str(raw)))


def video_classify_sample_handler(
    job_id: UUID, payload: dict[str, Any]
) -> dict[str, Any]:
    from uuid import UUID as _UUID

    from app.services.video_classify import run_video_classify_sample

    raw = payload.get("segment_id")
    if not raw:
        raise ValueError("video_classify_sample 缺少 segment_id")
    return run_video_classify_sample(_UUID(str(raw)))


def model_train_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from uuid import UUID as _UUID

    from app.services.ml_training import run_model_train

    raw = payload.get("training_run_id")
    if not raw:
        raise ValueError("model_train 缺少 training_run_id")
    return run_model_train(_UUID(str(raw)))


def model_infer_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from uuid import UUID as _UUID

    from app.services.ml_inference import run_model_infer

    raw = payload.get("inference_run_id")
    if not raw:
        raise ValueError("model_infer 缺少 inference_run_id")
    return run_model_infer(_UUID(str(raw)))


def assist_batch_handler(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    from app.services.assist import run_assist_batch

    return run_assist_batch(job_id, payload)


def assist_preset_install_handler(
    job_id: UUID, payload: dict[str, Any]
) -> dict[str, Any]:
    from app.services.assist_presets import run_assist_preset_job

    return run_assist_preset_job(job_id, payload)


register_handler("echo", echo_handler)
register_handler("frame_extract", frame_extract_handler)
register_handler("yolo_export", yolo_export_handler)
register_handler("yolo_import", yolo_import_handler)
register_handler("ndjson_import", ndjson_import_handler)
register_handler("server_ingest", server_ingest_handler)
register_handler("video_classify_sample", video_classify_sample_handler)
register_handler("model_train", model_train_handler)
register_handler("model_infer", model_infer_handler)
register_handler("assist_batch", assist_batch_handler)
register_handler("assist_preset_install", assist_preset_install_handler)
