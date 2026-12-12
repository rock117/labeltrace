"""推测 Run 执行：解析输入素材 → 执行器 → prediction_items。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.ml.base import InferContext
from app.ml.factory import get_infer_provider
from app.models.asset import Asset
from app.models.dataset_asset import DatasetAsset
from app.models.inference_run import InferenceRun
from app.models.library_asset import LibraryAsset
from app.models.ml_model import MlModel
from app.models.prediction_item import PredictionItem
from app.services.ml_eval import build_infer_summary

logger = get_logger("labeltrace.ml.infer")

_MAX_ASSETS = 100


def _load_assets(
    db: Session,
    *,
    project_id: UUID,
    input_kind: str,
    input_ref: dict[str, Any],
    limit: int,
) -> list[Asset]:
    if input_kind == "library":
        lid = input_ref.get("library_id") or input_ref.get("libraryId")
        if not lid:
            raise ValidationAppError("library 输入需要 library_id")
        library_id = UUID(str(lid))
        q = (
            select(Asset)
            .join(LibraryAsset, LibraryAsset.asset_id == Asset.id)
            .where(
                LibraryAsset.library_id == library_id,
                Asset.project_id == project_id,
                Asset.media_kind.in_(("image", "frame")),
                Asset.library_visible.is_(True),
            )
            .order_by(Asset.created_at.desc())
            .limit(limit)
        )
        return list(db.scalars(q).all())
    if input_kind == "dataset":
        did = input_ref.get("dataset_id") or input_ref.get("datasetId")
        if not did:
            raise ValidationAppError("dataset 输入需要 dataset_id")
        dataset_id = UUID(str(did))
        q = (
            select(Asset)
            .join(DatasetAsset, DatasetAsset.asset_id == Asset.id)
            .where(
                DatasetAsset.dataset_id == dataset_id,
                Asset.project_id == project_id,
                Asset.media_kind.in_(("image", "frame")),
            )
            .order_by(Asset.created_at.desc())
            .limit(limit)
        )
        return list(db.scalars(q).all())
    if input_kind == "assets":
        raw_ids = input_ref.get("asset_ids") or input_ref.get("assetIds") or []
        if not isinstance(raw_ids, list) or not raw_ids:
            raise ValidationAppError("assets 输入需要非空 asset_ids")
        ids = [UUID(str(x)) for x in raw_ids[:limit]]
        rows = list(
            db.scalars(
                select(Asset).where(
                    Asset.project_id == project_id,
                    Asset.id.in_(ids),
                    Asset.media_kind.in_(("image", "frame")),
                )
            ).all()
        )
        by_id = {a.id: a for a in rows}
        return [by_id[i] for i in ids if i in by_id]
    raise ValidationAppError(f"不支持的 input_kind: {input_kind}")


def run_model_infer(run_id: UUID) -> dict[str, Any]:
    db = SessionLocal()
    try:
        run = db.get(InferenceRun, run_id)
        if run is None:
            raise NotFoundError("推测任务不存在")
        model = db.get(MlModel, run.model_id)
        if model is None:
            raise NotFoundError("模型不存在")
        if model.status != "ready":
            raise ValidationAppError("模型未就绪")

        provider_id = run.executor  # 列名历史原因：存 provider id
        input_kind = run.input_kind
        input_ref = dict(run.input_ref or {})
        config = dict(run.config or {})
        project_id = run.project_id
        model_id = run.model_id
        classes = list(model.classes or [])
        max_assets = int(config.get("maxAssets") or _MAX_ASSETS)
        max_assets = max(1, min(max_assets, _MAX_ASSETS))

        assets = _load_assets(
            db,
            project_id=project_id,
            input_kind=input_kind,
            input_ref=input_ref,
            limit=max_assets,
        )
        asset_payloads = [
            {
                "id": a.id,
                "media_kind": a.media_kind,
                "width": a.width,
                "height": a.height,
            }
            for a in assets
        ]

        run.status = "running"
        run.progress = {"percent": 0.1, "message": "inferring", "total": len(assets)}
        db.commit()
        db.close()
    except Exception:
        db.close()
        raise

    try:
        provider = get_infer_provider(provider_id, config=config)
        result = provider.run(
            InferContext(
                run_id=run_id,
                project_id=project_id,
                model_id=model_id,
                classes=classes,
                input_kind=input_kind,
                input_ref=input_ref,
                config=config,
                max_assets=max_assets,
                provider_id=provider_id,
            ),
            asset_payloads,
        )
    except Exception as e:
        logger.exception("model_infer_failed run_id=%s", run_id)
        db = SessionLocal()
        try:
            run = db.get(InferenceRun, run_id)
            if run:
                run.status = "failed"
                run.error_message = str(e)
                run.finished_at = datetime.now(timezone.utc)
                db.commit()
        finally:
            db.close()
        raise

    db = SessionLocal()
    try:
        run = db.get(InferenceRun, run_id)
        if run is None:
            raise NotFoundError("推测任务不存在")
        stored: list[PredictionItem] = []
        for pred in result.predictions:
            item = PredictionItem(
                id=uuid4(),
                inference_run_id=run_id,
                asset_id=pred.asset_id,
                shapes=pred.shapes,
            )
            db.add(item)
            stored.append(item)
        model = db.get(MlModel, run.model_id)
        run.status = "succeeded"
        run.progress = {"percent": 1.0, "message": "done"}
        run.result_summary = build_infer_summary(
            db,
            items=stored,
            processed=result.processed,
            skipped=result.skipped,
            input_kind=run.input_kind,
            input_ref=dict(run.input_ref or {}),
            model=model,
        )
        run.finished_at = datetime.now(timezone.utc)
        db.commit()
        logger.info(
            "model_infer_done run_id=%s processed=%s skipped=%s",
            run_id,
            result.processed,
            result.skipped,
        )
        return {
            "runId": str(run_id),
            "processed": result.processed,
            "skipped": result.skipped,
        }
    finally:
        db.close()
