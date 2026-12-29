"""模型注册、训练 Run、推测 Run API。"""

from __future__ import annotations

from datetime import datetime
from pathlib import PurePosixPath
from typing import Annotated, Any, Literal
from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, File, Form, Query, UploadFile
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import (
    ALL_ROLES,
    OWNER_ROLES,
    WRITE_ROLES,
    CurrentUser,
    get_current_user,
    get_membership,
    has_any_role,
    require_project_role,
)
from app.core.errors import ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.jobs.service import JobService, get_job_service
from app.ml.factory import (
    default_infer_executor,
    default_train_executor,
    normalize_executor,
)
from app.models.asset import Asset
from app.models.dataset import Dataset
from app.models.inference_run import InferenceRun
from app.models.library import Library
from app.models.membership import Membership
from app.models.ml_model import MlModel
from app.models.ml_model_file import MlModelFile
from app.models.ml_model_tag import MlModelTag
from app.models.tag import Tag
from app.models.prediction_item import PredictionItem
from app.models.training_run import TrainingRun
from app.models.version import DatasetVersion
from app.services.assets import content_disposition_attachment
from app.services.project_tags import project_tags
from app.storage.factory import get_blob_store, get_default_write_backend
from app.services.ml_eval import build_infer_summary, render_infer_csv

router = APIRouter(tags=["ml"])
logger = get_logger("labeltrace.api.ml")


# ----- schemas -----


class ModelFileOut(BaseModel):
    id: UUID
    kind: str
    filename: str
    size_bytes: int


class ModelTagBrief(BaseModel):
    id: UUID
    name: str


class ModelOut(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    source: str
    status: str
    framework: str
    format: str
    version_id: UUID | None
    training_run_id: UUID | None
    classes: list[Any]
    metrics: dict[str, Any] | None
    notes: str | None
    desc: str | None = None
    created_by: str
    created_at: datetime
    files: list[ModelFileOut] = []
    tags: list[ModelTagBrief] = []


class ModelsPage(BaseModel):
    items: list[ModelOut]
    total: int
    limit: int
    offset: int


class TrainCreateIn(BaseModel):
    executor: str | None = None
    config: dict[str, Any] | None = None
    epochs: int | None = Field(None, ge=1, le=1000)


class TrainingRunOut(BaseModel):
    id: UUID
    project_id: UUID
    version_id: UUID
    dataset_id: UUID
    executor: str
    status: str
    config: dict[str, Any]
    progress: dict[str, Any] | None
    metrics: dict[str, Any] | None
    error_message: str | None
    job_id: UUID | None
    created_by: str
    created_at: datetime
    finished_at: datetime | None
    model_id: UUID | None = None


class TrainingRunsPage(BaseModel):
    items: list[TrainingRunOut]
    total: int
    limit: int
    offset: int


class InferCreateIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    model_id: UUID = Field(..., alias="modelId")
    input_kind: Literal["library", "dataset", "assets"] = Field(
        ..., alias="inputKind"
    )
    input_ref: dict[str, Any] = Field(..., alias="inputRef")
    executor: str | None = None
    config: dict[str, Any] | None = None

    model_config = {"populate_by_name": True}


class InferenceRunOut(BaseModel):
    id: UUID
    project_id: UUID
    model_id: UUID
    name: str
    executor: str
    input_kind: str
    input_ref: dict[str, Any]
    config: dict[str, Any]
    status: str
    progress: dict[str, Any] | None
    error_message: str | None
    result_summary: dict[str, Any] | None
    job_id: UUID | None
    created_by: str
    created_at: datetime
    finished_at: datetime | None


class InferenceRunsPage(BaseModel):
    items: list[InferenceRunOut]
    total: int
    limit: int
    offset: int


class PredictionOut(BaseModel):
    id: UUID
    asset_id: UUID
    shapes: list[Any]


class PredictionsPage(BaseModel):
    items: list[PredictionOut]
    total: int
    limit: int
    offset: int


def _files_for(db: Session, model_ids: list[UUID]) -> dict[UUID, list[ModelFileOut]]:
    if not model_ids:
        return {}
    rows = db.scalars(
        select(MlModelFile).where(MlModelFile.model_id.in_(model_ids))
    ).all()
    out: dict[UUID, list[ModelFileOut]] = {mid: [] for mid in model_ids}
    for f in rows:
        out.setdefault(f.model_id, []).append(
            ModelFileOut(
                id=f.id,
                kind=f.kind,
                filename=f.filename,
                size_bytes=int(f.size_bytes or 0),
            )
        )
    return out


def _tags_for_models(
    db: Session, models: list[MlModel]
) -> dict[UUID, list[ModelTagBrief]]:
    result: dict[UUID, list[ModelTagBrief]] = {}
    if not models:
        return result
    rows = db.execute(
        select(MlModelTag.model_id, Tag.id, Tag.name)
        .join(Tag, Tag.id == MlModelTag.tag_id)
        .join(MlModel, MlModel.id == MlModelTag.model_id)
        .where(
            MlModelTag.model_id.in_([m.id for m in models]),
            Tag.project_id == MlModel.project_id,
        )
        .order_by(Tag.name)
    )
    for mid, tid, name in rows:
        result.setdefault(mid, []).append(ModelTagBrief(id=tid, name=name))
    return result


def _model_out(
    m: MlModel,
    files: list[ModelFileOut] | None = None,
    tags: list[ModelTagBrief] | None = None,
) -> ModelOut:
    return ModelOut(
        id=m.id,
        project_id=m.project_id,
        name=m.name,
        source=m.source,
        status=m.status,
        framework=m.framework,
        format=m.format,
        version_id=m.version_id,
        training_run_id=m.training_run_id,
        classes=list(m.classes or []),
        metrics=m.metrics,
        notes=m.notes,
        desc=m.desc,
        created_by=m.created_by,
        created_at=m.created_at,
        files=files or [],
        tags=tags or [],
    )


def _train_out(r: TrainingRun, model_id: UUID | None = None) -> TrainingRunOut:
    return TrainingRunOut(
        id=r.id,
        project_id=r.project_id,
        version_id=r.version_id,
        dataset_id=r.dataset_id,
        executor=r.executor,
        status=r.status,
        config=dict(r.config or {}),
        progress=r.progress,
        metrics=r.metrics,
        error_message=r.error_message,
        job_id=r.job_id,
        created_by=r.created_by,
        created_at=r.created_at,
        finished_at=r.finished_at,
        model_id=model_id,
    )


def _backfill_infer_summary(db: Session, r: InferenceRun) -> None:
    """旧 Run 或缺评测字段时补全统计并写回。"""
    if r.status != "succeeded":
        return
    raw = dict(r.result_summary or {})
    by = raw.get("byClass")
    need = not isinstance(by, list) or "boxCount" not in raw
    if isinstance(by, list) and by and "precision" not in by[0] and r.input_kind == "dataset":
        need = True
    if isinstance(by, list) and by and "images" not in by[0]:
        need = True
    if not need:
        return
    items = list(
        db.scalars(
            select(PredictionItem).where(PredictionItem.inference_run_id == r.id)
        ).all()
    )
    model = db.get(MlModel, r.model_id)
    r.result_summary = build_infer_summary(
        db,
        items=items,
        processed=int(raw.get("processed") or len(items)),
        skipped=int(raw.get("skipped") or 0),
        input_kind=r.input_kind,
        input_ref=dict(r.input_ref or {}),
        model=model,
    )
    db.commit()
    db.refresh(r)


def _infer_out(r: InferenceRun) -> InferenceRunOut:
    return InferenceRunOut(
        id=r.id,
        project_id=r.project_id,
        model_id=r.model_id,
        name=r.name,
        executor=r.executor,
        input_kind=r.input_kind,
        input_ref=dict(r.input_ref or {}),
        config=dict(r.config or {}),
        status=r.status,
        progress=r.progress,
        error_message=r.error_message,
        result_summary=r.result_summary,
        job_id=r.job_id,
        created_by=r.created_by,
        created_at=r.created_at,
        finished_at=r.finished_at,
    )


def _clamp_num(raw: Any, default: float, lo: float, hi: float) -> float:
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return default
    return min(hi, max(lo, v))


def _infer_run_config(provider_id: str, raw: dict[str, Any] | None) -> dict[str, Any]:
    """按 Provider 冻结本次推测参数（provider id 存 Run.executor）。"""
    src = raw or {}
    max_assets = int(_clamp_num(src.get("maxAssets"), 100, 1, 100))
    if provider_id == "mock":
        return {"maxAssets": max_assets}
    conf = _clamp_num(src.get("conf"), 0.25, 0, 1)
    iou = _clamp_num(src.get("iou"), 0.45, 0, 1)
    imgsz = int(_clamp_num(src.get("imgsz"), 640, 32, 2048))
    out: dict[str, Any] = {
        "conf": conf,
        "iou": iou,
        "imgsz": imgsz,
        "maxAssets": max_assets,
    }
    # 远程：provider_options（driver/base_url/…）；兼容旧顶层 baseUrl
    po = src.get("provider_options") or src.get("providerOptions")
    if isinstance(po, dict):
        out["provider_options"] = dict(po)
    base = str(src.get("baseUrl") or src.get("base_url") or "").strip()
    if base:
        opts = dict(out.get("provider_options") or {})
        opts.setdefault("base_url", base)
        opts.setdefault("driver", "http_json")
        out["provider_options"] = opts
    return out


def _require_member(db: Session, project_id: UUID, user: CurrentUser) -> Membership:
    m = get_membership(db, project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return m


# ----- models -----


@router.get("/projects/{project_id}/models", response_model=ModelsPage)
def list_models(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
    tag_ids: Annotated[list[UUID] | None, Query(description="项目标签并集")] = None,
) -> ModelsPage:
    stmt = select(MlModel).where(MlModel.project_id == project_id)
    if tag_ids:
        project_tags(db, project_id, tag_ids)
        stmt = stmt.where(
            MlModel.id.in_(
                select(MlModelTag.model_id).where(MlModelTag.tag_id.in_(tag_ids))
            )
        )
    total = db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    rows = list(
        db.scalars(
            stmt.order_by(MlModel.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )
    ids = [m.id for m in rows]
    fmap = _files_for(db, ids)
    tmap = _tags_for_models(db, rows)
    return ModelsPage(
        items=[_model_out(m, fmap.get(m.id), tmap.get(m.id)) for m in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.post(
    "/projects/{project_id}/models/import",
    response_model=ModelOut,
    status_code=201,
)
async def import_model(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*OWNER_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
    name: Annotated[str | None, Form()] = None,
    notes: Annotated[str | None, Form()] = None,
    desc: Annotated[str | None, Form()] = None,
) -> ModelOut:
    raw = await file.read()
    if not raw:
        raise ValidationAppError("空文件")
    if len(raw) > 500 * 1024 * 1024:
        raise ValidationAppError("文件过大")
    fname = (file.filename or "weights.bin").strip() or "weights.bin"
    ext = PurePosixPath(fname.replace("\\", "/")).suffix.lower().lstrip(".")
    if not ext:
        ext = "bin"
        if "." not in fname:
            fname = f"{fname}.{ext}"
    model_id = uuid4()
    display = (name or "").strip() or fname
    if ext and not display.lower().endswith(f".{ext}"):
        display = f"{display}.{ext}"
    backend = get_default_write_backend()
    key = f"proj/{project_id}/ml_models/{model_id}/{fname}"
    get_blob_store(backend).put(key, raw, content_type=file.content_type)
    model = MlModel(
        id=model_id,
        project_id=project_id,
        name=display,
        source="import",
        status="ready",
        framework="yolo",
        format=ext,
        classes=[],
        notes=(notes or "").strip() or None,
        desc=(desc or "").strip() or None,
        created_by=user.id,
    )
    db.add(model)
    mf = MlModelFile(
        model_id=model_id,
        kind="weights",
        filename=fname,
        storage_backend=backend,
        storage_key=key,
        size_bytes=len(raw),
    )
    db.add(mf)
    db.commit()
    db.refresh(model)
    db.refresh(mf)
    logger.info(
        "ml_model_imported project_id=%s model_id=%s bytes=%s",
        project_id,
        model_id,
        len(raw),
    )
    tmap = _tags_for_models(db, [model])
    return _model_out(
        model,
        [
            ModelFileOut(
                id=mf.id,
                kind=mf.kind,
                filename=mf.filename,
                size_bytes=int(mf.size_bytes or 0),
            )
        ],
        tmap.get(model.id),
    )


@router.get("/models/{model_id}", response_model=ModelOut)
def get_model(
    model_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ModelOut:
    m = db.get(MlModel, model_id)
    if m is None:
        raise NotFoundError("模型不存在")
    _require_member(db, m.project_id, user)
    fmap = _files_for(db, [m.id])
    tmap = _tags_for_models(db, [m])
    return _model_out(m, fmap.get(m.id), tmap.get(m.id))


@router.get("/models/{model_id}/files/{file_id}/download")
def download_model_file(
    model_id: UUID,
    file_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    m = db.get(MlModel, model_id)
    if m is None:
        raise NotFoundError("模型不存在")
    _require_member(db, m.project_id, user)
    f = db.get(MlModelFile, file_id)
    if f is None or f.model_id != model_id:
        raise NotFoundError("文件不存在")
    store = get_blob_store(f.storage_backend)
    if not store.exists(f.storage_key):
        raise NotFoundError("文件内容不存在")
    body = b"".join(store.get(f.storage_key))
    return Response(
        content=body,
        media_type="application/octet-stream",
        headers={
            "Content-Disposition": content_disposition_attachment(f.filename),
        },
    )


@router.delete("/models/{model_id}", status_code=204)
def delete_model(
    model_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    m = db.get(MlModel, model_id)
    if m is None:
        raise NotFoundError("模型不存在")
    mem = _require_member(db, m.project_id, user)
    if not has_any_role(mem, OWNER_ROLES):
        raise ForbiddenError("仅负责人可删除模型")
    from app.db.soft_delete import mark_deleted

    files = list(
        db.scalars(select(MlModelFile).where(MlModelFile.model_id == model_id)).all()
    )
    runs = list(
        db.scalars(
            select(InferenceRun).where(InferenceRun.model_id == model_id)
        ).all()
    )
    run_ids = [r.id for r in runs]
    preds = (
        list(
            db.scalars(
                select(PredictionItem).where(
                    PredictionItem.inference_run_id.in_(run_ids)
                )
            ).all()
        )
        if run_ids
        else []
    )
    for row in [*preds, *runs, *files]:
        mark_deleted(row, user.id)
    mark_deleted(m, user.id)
    db.commit()
    logger.info("ml_model_soft_deleted model_id=%s user_id=%s", model_id, user.id)


# ----- training -----


@router.post(
    "/versions/{version_id}/training-runs",
    response_model=TrainingRunOut,
    status_code=201,
)
def create_training_run(
    version_id: UUID,
    body: TrainCreateIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> TrainingRunOut:
    version = db.get(DatasetVersion, version_id)
    if version is None:
        raise NotFoundError("版本不存在")
    dataset = db.get(Dataset, version.dataset_id)
    if dataset is None:
        raise NotFoundError("数据集不存在")
    mem = _require_member(db, dataset.project_id, user)
    if not has_any_role(mem, OWNER_ROLES):
        raise ForbiddenError("仅负责人可训练")
    executor = normalize_executor(
        body.executor, default=default_train_executor()
    )
    config = dict(body.config or {})
    if body.epochs is not None:
        config["epochs"] = body.epochs
    run = TrainingRun(
        project_id=dataset.project_id,
        version_id=version.id,
        dataset_id=dataset.id,
        executor=executor,
        status="queued",
        config=config,
        created_by=user.id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    job = jobs.enqueue(
        db,
        "model_train",
        {"training_run_id": str(run.id)},
        project_id=dataset.project_id,
        created_by=user.id,
    )
    run = db.get(TrainingRun, run.id)
    if run is not None:
        run.job_id = job.id
        db.commit()
        db.refresh(run)
    logger.info(
        "training_run_created run_id=%s version_id=%s executor=%s",
        run.id,
        version_id,
        executor,
    )
    return _train_out(run)


@router.get(
    "/projects/{project_id}/training-runs",
    response_model=TrainingRunsPage,
)
def list_training_runs(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
    version_id: Annotated[UUID | None, Query(alias="versionId")] = None,
) -> TrainingRunsPage:
    q = select(TrainingRun).where(TrainingRun.project_id == project_id)
    cq = select(func.count()).select_from(TrainingRun).where(
        TrainingRun.project_id == project_id
    )
    if version_id is not None:
        q = q.where(TrainingRun.version_id == version_id)
        cq = cq.where(TrainingRun.version_id == version_id)
    total = db.scalar(cq) or 0
    rows = list(
        db.scalars(
            q.order_by(TrainingRun.created_at.desc()).limit(limit).offset(offset)
        ).all()
    )
    model_by_run: dict[UUID, UUID] = {}
    if rows:
        for mid, rid in db.execute(
            select(MlModel.id, MlModel.training_run_id).where(
                MlModel.training_run_id.in_([r.id for r in rows])
            )
        ):
            if rid:
                model_by_run[rid] = mid
    return TrainingRunsPage(
        items=[_train_out(r, model_by_run.get(r.id)) for r in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.get("/training-runs/{run_id}", response_model=TrainingRunOut)
def get_training_run(
    run_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> TrainingRunOut:
    r = db.get(TrainingRun, run_id)
    if r is None:
        raise NotFoundError("训练任务不存在")
    _require_member(db, r.project_id, user)
    mid = db.scalar(
        select(MlModel.id).where(MlModel.training_run_id == run_id).limit(1)
    )
    return _train_out(r, mid)


# ----- inference -----


@router.post(
    "/projects/{project_id}/inference-runs",
    response_model=InferenceRunOut,
    status_code=201,
)
def create_inference_run(
    project_id: UUID,
    body: InferCreateIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> InferenceRunOut:
    model = db.get(MlModel, body.model_id)
    if model is None or model.project_id != project_id:
        raise NotFoundError("模型不存在")
    if model.status != "ready":
        raise ValidationAppError("模型未就绪")
    kind = body.input_kind
    ref = dict(body.input_ref or {})
    if kind == "library":
        lid = ref.get("library_id") or ref.get("libraryId")
        if not lid:
            raise ValidationAppError("library 需要 library_id")
        lib = db.get(Library, UUID(str(lid)))
        if lib is None or lib.project_id != project_id:
            raise ValidationAppError("素材库不属于本项目")
        ref = {"library_id": str(lib.id)}
    elif kind == "dataset":
        did = ref.get("dataset_id") or ref.get("datasetId")
        if not did:
            raise ValidationAppError("dataset 需要 dataset_id")
        ds = db.get(Dataset, UUID(str(did)))
        if ds is None or ds.project_id != project_id:
            raise ValidationAppError("数据集不属于本项目")
        ref = {"dataset_id": str(ds.id)}
    elif kind == "assets":
        raw_ids = ref.get("asset_ids") or ref.get("assetIds") or []
        if not isinstance(raw_ids, list) or not raw_ids:
            raise ValidationAppError("assets 需要非空 asset_ids")
        if len(raw_ids) > 200:
            raise ValidationAppError("单次最多 200 个 asset_ids")
        ref = {"asset_ids": [str(UUID(str(x))) for x in raw_ids]}
    else:
        raise ValidationAppError("无效 input_kind")

    name = body.name.strip()
    if not name:
        raise ValidationAppError("请填写推测名称")
    executor = normalize_executor(
        body.executor, default=default_infer_executor()
    )
    if executor == "local":
        fmt = (model.format or "").lower().lstrip(".")
        if fmt not in ("pt", "pth"):
            raise ValidationAppError("本机推测仅支持 .pt / .pth 权重")
    run = InferenceRun(
        project_id=project_id,
        model_id=model.id,
        name=name,
        executor=executor,
        input_kind=kind,
        input_ref=ref,
        config=_infer_run_config(executor, body.config),
        status="queued",
        created_by=user.id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)
    job = jobs.enqueue(
        db,
        "model_infer",
        {"inference_run_id": str(run.id)},
        project_id=project_id,
        created_by=user.id,
    )
    run = db.get(InferenceRun, run.id)
    if run is not None:
        run.job_id = job.id
        db.commit()
        db.refresh(run)
    logger.info(
        "inference_run_created run_id=%s model_id=%s kind=%s",
        run.id,
        model.id,
        kind,
    )
    return _infer_out(run)


@router.get(
    "/projects/{project_id}/inference-runs",
    response_model=InferenceRunsPage,
)
def list_inference_runs(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> InferenceRunsPage:
    total = db.scalar(
        select(func.count())
        .select_from(InferenceRun)
        .where(InferenceRun.project_id == project_id)
    ) or 0
    rows = list(
        db.scalars(
            select(InferenceRun)
            .where(InferenceRun.project_id == project_id)
            .order_by(InferenceRun.created_at.desc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return InferenceRunsPage(
        items=[_infer_out(r) for r in rows],
        total=int(total),
        limit=limit,
        offset=offset,
    )


@router.get("/inference-runs/{run_id}", response_model=InferenceRunOut)
def get_inference_run(
    run_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> InferenceRunOut:
    r = db.get(InferenceRun, run_id)
    if r is None:
        raise NotFoundError("推测任务不存在")
    _require_member(db, r.project_id, user)
    _backfill_infer_summary(db, r)
    return _infer_out(r)


@router.get("/inference-runs/{run_id}/export")
def export_inference_run(
    run_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    r = db.get(InferenceRun, run_id)
    if r is None:
        raise NotFoundError("推测任务不存在")
    _require_member(db, r.project_id, user)
    if r.status != "succeeded":
        raise ValidationAppError("推测尚未完成，无法导出")
    _backfill_infer_summary(db, r)
    items = list(
        db.scalars(
            select(PredictionItem)
            .where(PredictionItem.inference_run_id == run_id)
            .order_by(PredictionItem.created_at.asc())
        ).all()
    )
    names: dict[UUID, str] = {}
    if items:
        for aid, fname in db.execute(
            select(Asset.id, Asset.filename).where(
                Asset.id.in_([p.asset_id for p in items])
            )
        ):
            names[aid] = fname or ""
    body = render_infer_csv(
        dict(r.result_summary or {}),
        [
            (str(p.asset_id), names.get(p.asset_id, ""), list(p.shapes or []))
            for p in items
        ],
    )
    logger.info("inference_export run_id=%s bytes=%s", run_id, len(body))
    return Response(
        content=body,
        media_type="text/csv; charset=utf-8",
        headers={
            "Content-Disposition": content_disposition_attachment(
                f"infer-{str(run_id)[:8]}.csv"
            ),
        },
    )


@router.get(
    "/inference-runs/{run_id}/predictions",
    response_model=PredictionsPage,
)
def list_predictions(
    run_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> PredictionsPage:
    r = db.get(InferenceRun, run_id)
    if r is None:
        raise NotFoundError("推测任务不存在")
    _require_member(db, r.project_id, user)
    total = db.scalar(
        select(func.count())
        .select_from(PredictionItem)
        .where(PredictionItem.inference_run_id == run_id)
    ) or 0
    rows = list(
        db.scalars(
            select(PredictionItem)
            .where(PredictionItem.inference_run_id == run_id)
            .order_by(PredictionItem.created_at.asc())
            .limit(limit)
            .offset(offset)
        ).all()
    )
    return PredictionsPage(
        items=[
            PredictionOut(id=p.id, asset_id=p.asset_id, shapes=list(p.shapes or []))
            for p in rows
        ],
        total=int(total),
        limit=limit,
        offset=offset,
    )
