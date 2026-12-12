"""训练 Run 执行：执行器产出 → Blob → 登记模型。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.ml.factory import get_train_provider
from app.ml.base import TrainContext
from app.models.ml_model import MlModel
from app.models.ml_model_file import MlModelFile
from app.models.training_run import TrainingRun
from app.models.version import DatasetVersion
from app.storage.factory import get_blob_store, get_default_write_backend

logger = get_logger("labeltrace.ml.train")


def _set_run(
    db: Session,
    run: TrainingRun,
    *,
    status: str,
    progress: dict[str, Any] | None = None,
    metrics: dict[str, Any] | None = None,
    error: str | None = None,
    finished: bool = False,
) -> None:
    run.status = status
    if progress is not None:
        run.progress = progress
    if metrics is not None:
        run.metrics = metrics
    if error is not None:
        run.error_message = error
    if finished:
        run.finished_at = datetime.now(timezone.utc)
    db.commit()


def run_model_train(run_id: UUID) -> dict[str, Any]:
    """Job 入口。短任务；仍按阶段 commit，不跨长 IO 持无用连接过久。"""
    db = SessionLocal()
    try:
        run = db.get(TrainingRun, run_id)
        if run is None:
            raise NotFoundError("训练任务不存在")
        version = db.get(DatasetVersion, run.version_id)
        if version is None:
            raise NotFoundError("版本不存在")

        classes = list(version.classes or [])
        provider_id = run.executor  # 列名历史原因：存 provider id
        config = dict(run.config or {})
        project_id = run.project_id
        version_id = run.version_id
        created_by = run.created_by
        _set_run(
            db,
            run,
            status="running",
            progress={"percent": 0.1, "message": "starting"},
        )
        db.close()
    except Exception:
        db.close()
        raise

    try:
        provider = get_train_provider(provider_id, config=config)
        result = provider.run(
            TrainContext(
                run_id=run_id,
                project_id=project_id,
                version_id=version_id,
                classes=classes if isinstance(classes, list) else [],
                config=config,
                provider_id=provider_id,
            )
        )
    except ValidationAppError as e:
        db = SessionLocal()
        try:
            run = db.get(TrainingRun, run_id)
            if run:
                _set_run(
                    db,
                    run,
                    status="failed",
                    error=e.message,
                    finished=True,
                )
        finally:
            db.close()
        raise
    except Exception as e:
        logger.exception("model_train_failed run_id=%s", run_id)
        db = SessionLocal()
        try:
            run = db.get(TrainingRun, run_id)
            if run:
                _set_run(
                    db,
                    run,
                    status="failed",
                    error=str(e),
                    finished=True,
                )
        finally:
            db.close()
        raise

    db = SessionLocal()
    try:
        run = db.get(TrainingRun, run_id)
        if run is None:
            raise NotFoundError("训练任务不存在")
        backend = get_default_write_backend()
        store = get_blob_store(backend)
        model_id = uuid4()
        vname = ""
        version = db.get(DatasetVersion, version_id)
        if version is not None:
            vname = version.name
        model_name = f"{vname or 'version'}_train_{str(run_id)[:8]}.pt"
        model = MlModel(
            id=model_id,
            project_id=project_id,
            name=model_name,
            source="training",
            status="ready",
            framework="yolo",
            format="pt",
            version_id=version_id,
            training_run_id=run_id,
            classes=classes if isinstance(classes, list) else [],
            metrics=result.metrics,
            created_by=created_by,
        )
        db.add(model)
        file_meta: list[dict[str, Any]] = []
        for art in result.artifacts:
            key = f"proj/{project_id}/ml_models/{model_id}/{art.filename}"
            store.put(key, art.body, content_type=art.content_type)
            mf = MlModelFile(
                model_id=model_id,
                kind=art.kind,
                filename=art.filename,
                storage_backend=backend,
                storage_key=key,
                size_bytes=len(art.body),
            )
            db.add(mf)
            file_meta.append(
                {
                    "kind": art.kind,
                    "filename": art.filename,
                    "bytes": len(art.body),
                }
            )
        _set_run(
            db,
            run,
            status="succeeded",
            progress={"percent": 1.0, "message": "done"},
            metrics=result.metrics,
            finished=True,
        )
        logger.info(
            "model_train_done run_id=%s model_id=%s artifacts=%s",
            run_id,
            model_id,
            len(file_meta),
        )
        return {
            "runId": str(run_id),
            "modelId": str(model_id),
            "metrics": result.metrics,
            "artifacts": file_meta,
        }
    finally:
        db.close()
