"""标注台 AI 辅助 API。"""

from __future__ import annotations

from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import (
    WRITE_ROLES,
    CurrentUser,
    get_current_user,
    get_membership,
    has_any_role,
)
from app.core.errors import ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal, get_db
from app.jobs.service import JobService, get_job_service
from app.models.annotation import Annotation
from app.models.assist_suggestion import AssistSuggestion
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.services.assist import (
    accept_suggestions,
    reject_suggestions,
    run_suggest_click,
    run_suggest_image,
)
from app.services.assist_catalog import KINDS, list_enabled
from app.services.assignment import must_list_mine_only
from app.services.dataset_member_filter import (
    MemberListFilter,
    resolve_member_asset_ids,
)
from pathlib import Path

router = APIRouter(tags=["assist"])
logger = get_logger("labeltrace.api.assist")

# 仅约束显式「最多张数」；省略 maxAssets 时按范围全量入队（不设上限）
MAX_BATCH = 10_000


class AssistModelPublicOut(BaseModel):
    id: UUID
    display_name: str
    kind: str
    is_default: bool
    sort_order: int
    description: str | None = None
    # 脱敏：仅文件名，不暴露绝对盘符
    weight_label: str | None = None
    # 推理集成身份；local 或具名远程（勿暴露密钥）
    provider: str = "local"
    # 任务类型（如 grounding_dino）；标注台据此露出提示词
    xal_type: str | None = None


class AssistModelPublicPage(BaseModel):
    items: list[AssistModelPublicOut]
    total: int
    limit: int
    offset: int


def _weight_label(path: str) -> str:
    raw = (path or "").strip()
    if not raw:
        return ""
    name = Path(raw).name
    return name or raw


@router.get("/assist-models", response_model=AssistModelPublicPage)
def list_assist_models_public(
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    kind: str | None = Query(None),
    limit: int = Query(40, ge=1, le=200),
    offset: int = Query(0, ge=0),
) -> AssistModelPublicPage:
    """标注台只读：仅启用项；路径脱敏为文件名。须登录（与 suggest 写权限一致由调用方再校验项目）。"""
    del user  # 鉴权由 get_current_user 完成
    k = None
    if kind is not None:
        if kind not in KINDS:
            raise ValidationAppError("kind 须为 detect 或 segment")
        k = kind  # type: ignore[assignment]
    rows = list_enabled(db, kind=k)
    total = len(rows)
    page = rows[offset : offset + limit]
    return AssistModelPublicPage(
        items=[
            AssistModelPublicOut(
                id=r.id,
                display_name=r.display_name,
                kind=r.kind,
                is_default=bool(r.is_default),
                sort_order=int(r.sort_order),
                description=r.description,
                weight_label=_weight_label(r.weight_path),
                provider=(getattr(r, "provider", None) or "local"),
                xal_type=(getattr(r, "xal_type", None) or None),
            )
            for r in page
        ],
        total=total,
        limit=limit,
        offset=offset,
    )


class SuggestImageIn(BaseModel):
    asset_id: UUID = Field(..., alias="assetId")
    conf: float = Field(0.25, ge=0.01, le=1.0)
    iou: float = Field(0.45, ge=0.01, le=1.0)
    model_id: str | None = Field(None, alias="modelId")
    prompt: str | None = None

    model_config = {"populate_by_name": True}


class ClickMark(BaseModel):
    type: Literal["point", "rectangle"]
    data: list[float]
    label: int = 1


class SuggestClickIn(BaseModel):
    asset_id: UUID = Field(..., alias="assetId")
    marks: list[ClickMark]
    output: Literal["rect", "polygon"] = "rect"
    active_class_id: str | None = Field(None, alias="activeClassId")
    model_id: str | None = Field(None, alias="modelId")

    model_config = {"populate_by_name": True}


class BatchIn(BaseModel):
    """批量自动标注入队。

    scope:
    - unlabeled / all：全集（纯 annotator 强制只含分给自己的）
    - assets：显式 assetIds（勾选）
    - filtered：与成员列表同一套筛选字段（AND）；须由产品显式选择，不静默跟 UI
    """

    scope: Literal["unlabeled", "all", "assets", "filtered"] = "unlabeled"
    asset_ids: list[UUID] | None = Field(None, alias="assetIds")
    conf: float = Field(0.25, ge=0.01, le=1.0)
    iou: float = Field(0.45, ge=0.01, le=1.0)
    # None = 范围内不截断；有值时为显式上限
    max_assets: int | None = Field(None, alias="maxAssets", ge=1, le=MAX_BATCH)
    model_id: str | None = Field(None, alias="modelId")
    prompt: str | None = None
    # scope=filtered 时与 GET …/assets 对齐
    mine: bool = False
    assignee: str | None = None
    ann_status: Literal[
        "all",
        "none",
        "in_review",
        "rejected",
        "ready",
        "submitted",
        "ready_empty",
        "todo_annotate",
        "draft",
    ] = Field("all", alias="annStatus")
    assist: Literal["all", "suggestion", "accepted"] = "all"
    source_kind: Literal["upload", "ingest", "import", "extract"] | None = Field(
        None, alias="sourceKind"
    )
    extract_job_id: UUID | None = Field(None, alias="extractJobId")
    import_id: UUID | None = Field(None, alias="importId")
    class_id: UUID | None = Field(None, alias="classId")
    frame_index_min: int | None = Field(None, alias="frameIndexMin", ge=0)
    frame_index_max: int | None = Field(None, alias="frameIndexMax", ge=0)

    model_config = {"populate_by_name": True}


class AcceptIn(BaseModel):
    indices: list[int] | None = None
    class_overrides: dict[int, str] | None = Field(None, alias="classOverrides")

    model_config = {"populate_by_name": True}


class RejectIn(BaseModel):
    indices: list[int] | None = None


class SuggestionOut(BaseModel):
    id: UUID
    dataset_id: UUID
    asset_id: UUID
    source: str
    items: list[Any]
    model_id: str
    job_id: UUID | None


def _require_write(db: Session, ds: Dataset, user: CurrentUser) -> None:
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")


def _sug_out(row: AssistSuggestion) -> SuggestionOut:
    return SuggestionOut(
        id=row.id,
        dataset_id=row.dataset_id,
        asset_id=row.asset_id,
        source=row.source,
        items=list(row.items or []),
        model_id=row.model_id,
        job_id=row.job_id,
    )


@router.post(
    "/datasets/{dataset_id}/assist/suggest-image",
    response_model=SuggestionOut,
)
def suggest_image(
    dataset_id: UUID,
    body: SuggestImageIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> SuggestionOut:
    # 鉴权后立刻还连接，再推理（避免长占 QueuePool）
    db = SessionLocal()
    try:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise NotFoundError("数据集不存在")
        _require_write(db, ds, user)
    finally:
        db.close()
    row = run_suggest_image(
        dataset_id=dataset_id,
        asset_id=body.asset_id,
        user_id=user.id,
        conf=body.conf,
        iou=body.iou,
        model_id=body.model_id,
        prompt=body.prompt,
    )
    return _sug_out(row)


@router.post(
    "/datasets/{dataset_id}/assist/suggest-click",
    response_model=SuggestionOut,
)
def suggest_click(
    dataset_id: UUID,
    body: SuggestClickIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
) -> SuggestionOut:
    if not body.marks:
        raise ValidationAppError("需要至少一个点选标记")
    db = SessionLocal()
    try:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise NotFoundError("数据集不存在")
        _require_write(db, ds, user)
    finally:
        db.close()
    row = run_suggest_click(
        dataset_id=dataset_id,
        asset_id=body.asset_id,
        user_id=user.id,
        marks=[m.model_dump() for m in body.marks],
        output=body.output,
        active_class_id=body.active_class_id,
        model_id=body.model_id,
    )
    return _sug_out(row)


@router.post("/datasets/{dataset_id}/assist/batch")
def create_batch(
    dataset_id: UUID,
    body: BatchIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> dict[str, Any]:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _require_write(db, ds, user)
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    force_mine = must_list_mine_only(m)
    asset_ids: list[UUID]
    if body.scope == "assets":
        raw = body.asset_ids or []
        if not raw:
            raise ValidationAppError("assets 范围需要 assetIds")
        asset_ids = list(raw)
        for aid in asset_ids:
            row = db.get(DatasetAsset, (dataset_id, aid))
            if row is None:
                raise ValidationAppError("存在不属于本数据集的 assetId")
            if force_mine and row.assignee_user_id != user.id:
                raise ValidationAppError("所选含未分配给自己的成员")
    elif body.scope == "filtered":
        asset_ids = resolve_member_asset_ids(
            db,
            dataset_id,
            user_id=user.id,
            membership=m,
            filt=MemberListFilter(
                mine=body.mine or force_mine,
                assignee=None if force_mine else body.assignee,
                ann_status=body.ann_status,
                assist=body.assist,
                source_kind=body.source_kind,
                extract_job_id=body.extract_job_id,
                import_id=body.import_id,
                class_id=body.class_id,
                frame_index_min=body.frame_index_min,
                frame_index_max=body.frame_index_max,
            ),
        )
    else:
        # unlabeled / all：与成员列表可见范围一致（纯 annotator 只含自己的）
        members = resolve_member_asset_ids(
            db,
            dataset_id,
            user_id=user.id,
            membership=m,
            filt=MemberListFilter(mine=force_mine),
        )
        if body.scope == "all":
            asset_ids = list(members)
        elif not members:
            asset_ids = []
        else:
            # unlabeled：无 annotation 行即未处理
            has_ann = {
                r
                for r in db.scalars(
                    select(Annotation.asset_id).where(
                        Annotation.dataset_id == dataset_id,
                        Annotation.asset_id.in_(members),
                    )
                ).all()
            }
            asset_ids = [a for a in members if a not in has_ann]
    if body.max_assets is not None:
        asset_ids = asset_ids[: body.max_assets]
    if not asset_ids:
        raise ValidationAppError("没有可自动标注的素材")
    if body.model_id:
        from app.services.assist_catalog import resolve_assist_weight

        # 入队前校验 modelId，避免 worker 才失败
        resolve_assist_weight(db, kind="detect", model_id=body.model_id)
    total_n = len(asset_ids)
    job = jobs.enqueue(
        db,
        "assist_batch",
        {
            "dataset_id": str(dataset_id),
            "dataset_name": ds.name,
            "user_id": user.id,
            "asset_ids": [str(a) for a in asset_ids],
            "conf": body.conf,
            "iou": body.iou,
            "model_id": body.model_id,
            "prompt": body.prompt,
            "total": total_n,
        },
        project_id=ds.project_id,
        created_by=user.id,
        name=f"批量自动标注 · {ds.name}",
    )
    # 列表接口不带 payload，写入 result 便于排队态也能看到数据集名与总数
    job.result = {
        "dataset_id": str(dataset_id),
        "dataset_name": ds.name,
        "done": 0,
        "failed": 0,
        "processed": 0,
        "total": total_n,
        "message": f"「{ds.name}」· 已完成 0/{total_n}",
        "phase": "pending",
    }
    db.commit()
    logger.info(
        "assist_batch_enqueued dataset_id=%s job_id=%s n=%s",
        dataset_id,
        job.id,
        total_n,
    )
    return {
        "jobId": str(job.id),
        "assetCount": len(asset_ids),
        "status": job.status,
    }


@router.get(
    "/datasets/{dataset_id}/assets/{asset_id}/assist-suggestions",
    response_model=SuggestionOut | None,
)
def get_suggestions(
    dataset_id: UUID,
    asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SuggestionOut | None:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    row = db.scalar(
        select(AssistSuggestion).where(
            AssistSuggestion.dataset_id == dataset_id,
            AssistSuggestion.asset_id == asset_id,
        )
    )
    if row is None:
        return None
    return _sug_out(row)


@router.get("/datasets/{dataset_id}/assist/suggestion-flags")
def suggestion_flags(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    asset_ids: Annotated[list[UUID] | None, Query(alias="assetId")] = None,
) -> dict[str, bool]:
    """胶片条：哪些 asset 有未消费建议。"""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    q = select(AssistSuggestion.asset_id).where(
        AssistSuggestion.dataset_id == dataset_id
    )
    if asset_ids:
        q = q.where(AssistSuggestion.asset_id.in_(asset_ids[:200]))
    ids = list(db.scalars(q).all())
    return {str(i): True for i in ids}


@router.post(
    "/datasets/{dataset_id}/assets/{asset_id}/assist-suggestions/accept",
)
def accept(
    dataset_id: UUID,
    asset_id: UUID,
    body: AcceptIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _require_write(db, ds, user)
    overrides: dict[int, str] | None = None
    if body.class_overrides:
        overrides = {int(k): str(v) for k, v in body.class_overrides.items()}
    ann = accept_suggestions(
        db,
        dataset_id=dataset_id,
        asset_id=asset_id,
        user_id=user.id,
        indices=body.indices,
        class_overrides=overrides,
    )
    return {"ok": True, "status": ann.status, "itemCount": len(ann.shapes.get("items") or [])}


@router.post(
    "/datasets/{dataset_id}/assets/{asset_id}/assist-suggestions/reject",
)
def reject(
    dataset_id: UUID,
    asset_id: UUID,
    body: RejectIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> dict[str, Any]:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _require_write(db, ds, user)
    reject_suggestions(
        db,
        dataset_id=dataset_id,
        asset_id=asset_id,
        user_id=user.id,
        indices=body.indices,
    )
    return {"ok": True}
