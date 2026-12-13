"""标注 PUT/GET / 审核通过驳回 / 批量推进草稿。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.annotation.registry import INTERNAL_FORMAT, get_registry
from app.auth.deps import (
    WRITE_ROLES,
    CurrentUser,
    get_current_user,
    get_membership,
    has_any_role,
)
from app.core.errors import ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.annotation import Annotation
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.services.ann_status import (
    STATUS_DRAFT,
    STATUS_IN_REVIEW,
    STATUS_READY,
    is_ready,
    normalize_ann_status,
    normalize_review_mode,
    promote_draft_target,
)
from app.services.assignment import (
    can_annotate_member,
    is_project_owner,
    require_can_annotate,
)

router = APIRouter(tags=["annotations"])
logger = get_logger("labeltrace.api.annotations")


class AnnotationPut(BaseModel):
    shapes: dict[str, Any] = Field(
        ...,
        description='{"format":"xyxy_abs","items":[...]}',
    )
    # submitted 为 ready 的兼容别名
    status: Literal["draft", "in_review", "ready", "submitted"] = "draft"


class AnnotationOut(BaseModel):
    dataset_id: UUID
    asset_id: UUID
    shapes: dict[str, Any]
    status: str
    rejected_at: datetime | None = None
    updated_by: str
    updated_at: datetime | None = None


class SubmitDraftsOut(BaseModel):
    updated: int
    already_submitted: int  # 已非 draft（ready / in_review）
    without_annotation: int


def _empty_shapes() -> dict[str, Any]:
    return {"format": INTERNAL_FORMAT, "items": []}


def _out(ann: Annotation) -> AnnotationOut:
    st = normalize_ann_status(ann.status) or STATUS_DRAFT
    return AnnotationOut(
        dataset_id=ann.dataset_id,
        asset_id=ann.asset_id,
        shapes=ann.shapes,
        status=st,
        rejected_at=ann.rejected_at,
        updated_by=ann.updated_by,
        updated_at=ann.updated_at,
    )


def _apply_status_side_effects(ann: Annotation, status: str) -> None:
    """交审/就绪清除驳回标记；保持 draft 不清除。"""
    if status != STATUS_DRAFT:
        ann.rejected_at = None


def _resolve_write_status(
    *,
    requested: str,
    review_mode: str | None,
    owner: bool,
) -> str:
    st = normalize_ann_status(requested)
    if st is None:
        raise ValidationAppError(f"非法标注状态: {requested}")
    mode = normalize_review_mode(review_mode)
    if st == STATUS_DRAFT:
        return STATUS_DRAFT
    if st == STATUS_IN_REVIEW:
        if mode == "off":
            return STATUS_READY
        return STATUS_IN_REVIEW
    # ready
    if mode == "on" and not owner:
        raise ForbiddenError("审核开启时仅负责人可标记就绪，请交审待审")
    return STATUS_READY


@router.put(
    "/datasets/{dataset_id}/assets/{asset_id}/annotation",
    response_model=AnnotationOut,
)
def put_annotation(
    dataset_id: UUID,
    asset_id: UUID,
    body: AnnotationPut,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AnnotationOut:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    member = db.get(DatasetAsset, (dataset_id, asset_id))
    if member is None:
        raise ValidationAppError("素材不是该数据集成员，无法标注")
    require_can_annotate(m, member, user.id)

    owner = is_project_owner(m)
    status = _resolve_write_status(
        requested=body.status,
        review_mode=getattr(ds, "review_mode", None),
        owner=owner,
    )

    enabled = list(ds.enabled_annotation_types or ["rect"])
    from app.services.project_classes import class_id_set

    shapes = get_registry().validate_shapes(
        body.shapes,
        enabled_types=enabled,
        allowed_class_ids=class_id_set(db, dataset_id),
    )

    ann = db.scalar(
        select(Annotation).where(
            Annotation.dataset_id == dataset_id,
            Annotation.asset_id == asset_id,
        )
    )
    prev_status = normalize_ann_status(ann.status) if ann is not None else None
    if ann is None:
        ann = Annotation(
            dataset_id=dataset_id,
            asset_id=asset_id,
            shapes=shapes,
            status=status,
            updated_by=user.id,
        )
        db.add(ann)
    else:
        ann.shapes = shapes
        ann.status = status
        ann.updated_by = user.id
    _apply_status_side_effects(ann, status)
    db.commit()
    db.refresh(ann)
    # 高频草稿保存不记审计；仅状态推进（交审/就绪）记一条
    if status != STATUS_DRAFT and status != prev_status:
        from app.services.system_events import record_audit

        record_audit(
            action="annotation.status",
            summary=f"标注状态 {prev_status or '∅'}→{status}（数据集 {dataset_id}）",
            project_id=ds.project_id,
            actor_user_id=user.id,
            resource_type="annotation",
            resource_id=f"{dataset_id}|{asset_id}",
            detail={
                "asset_id": str(asset_id),
                "from": prev_status,
                "to": status,
            },
        )
    logger.info(
        "annotation_saved dataset_id=%s asset_id=%s items=%s status=%s",
        dataset_id,
        asset_id,
        len(shapes["items"]),
        status,
    )
    return _out(ann)


@router.get(
    "/datasets/{dataset_id}/assets/{asset_id}/annotation",
    response_model=AnnotationOut,
)
def get_annotation(
    dataset_id: UUID,
    asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AnnotationOut:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    member = db.get(DatasetAsset, (dataset_id, asset_id))
    if member is None:
        raise NotFoundError("素材不是该数据集成员")

    ann = db.scalar(
        select(Annotation).where(
            Annotation.dataset_id == dataset_id,
            Annotation.asset_id == asset_id,
        )
    )
    if ann is None:
        return AnnotationOut(
            dataset_id=dataset_id,
            asset_id=asset_id,
            shapes=_empty_shapes(),
            status=STATUS_DRAFT,
            updated_by=user.id,
            updated_at=None,
        )
    return _out(ann)


@router.post(
    "/datasets/{dataset_id}/assets/{asset_id}/annotation/approve",
    response_model=AnnotationOut,
)
def approve_annotation(
    dataset_id: UUID,
    asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AnnotationOut:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not is_project_owner(m):
        raise ForbiddenError("仅负责人可通过审核")
    ann = db.scalar(
        select(Annotation).where(
            Annotation.dataset_id == dataset_id,
            Annotation.asset_id == asset_id,
        )
    )
    if ann is None:
        raise NotFoundError("尚无标注，无法通过")
    cur = normalize_ann_status(ann.status)
    if cur == STATUS_READY:
        return _out(ann)
    if cur != STATUS_IN_REVIEW and normalize_review_mode(ds.review_mode) == "on":
        raise ValidationAppError("仅待审标注可通过；请先交审")
    ann.status = STATUS_READY
    ann.rejected_at = None
    ann.updated_by = user.id
    db.commit()
    db.refresh(ann)
    logger.info(
        "annotation_approved dataset_id=%s asset_id=%s", dataset_id, asset_id
    )
    from app.services.system_events import record_audit

    record_audit(
        action="annotation.approve",
        summary=f"审核通过标注（数据集 {ds.name}）",
        project_id=ds.project_id,
        actor_user_id=user.id,
        resource_type="annotation",
        resource_id=f"{dataset_id}|{asset_id}",
        detail={"asset_id": str(asset_id)},
    )
    return _out(ann)


@router.post(
    "/datasets/{dataset_id}/assets/{asset_id}/annotation/reject",
    response_model=AnnotationOut,
)
def reject_annotation(
    dataset_id: UUID,
    asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AnnotationOut:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not is_project_owner(m):
        raise ForbiddenError("仅负责人可驳回")
    ann = db.scalar(
        select(Annotation).where(
            Annotation.dataset_id == dataset_id,
            Annotation.asset_id == asset_id,
        )
    )
    if ann is None:
        raise NotFoundError("尚无标注，无法驳回")
    if normalize_ann_status(ann.status) != STATUS_IN_REVIEW:
        raise ValidationAppError("仅待审标注可驳回")
    ann.status = STATUS_DRAFT
    ann.rejected_at = datetime.now(timezone.utc)
    ann.updated_by = user.id
    db.commit()
    db.refresh(ann)
    logger.info(
        "annotation_rejected dataset_id=%s asset_id=%s", dataset_id, asset_id
    )
    from app.services.system_events import record_audit

    record_audit(
        action="annotation.reject",
        summary=f"驳回标注（数据集 {ds.name}）",
        project_id=ds.project_id,
        actor_user_id=user.id,
        resource_type="annotation",
        resource_id=f"{dataset_id}|{asset_id}",
        detail={"asset_id": str(asset_id)},
    )
    return _out(ann)


@router.post(
    "/datasets/{dataset_id}/annotations/submit-drafts",
    response_model=SubmitDraftsOut,
)
def submit_all_drafts(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> SubmitDraftsOut:
    """将 draft 推进为 ready（审核关）或 in_review（审核开）。"""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")

    target = promote_draft_target(getattr(ds, "review_mode", None))
    # 非 owner 在审核开启时只能推到 in_review
    if target == STATUS_READY and not is_project_owner(m):
        if normalize_review_mode(ds.review_mode) == "on":
            target = STATUS_IN_REVIEW

    rows = list(
        db.scalars(
            select(DatasetAsset).where(DatasetAsset.dataset_id == dataset_id)
        ).all()
    )
    if not is_project_owner(m):
        rows = [r for r in rows if can_annotate_member(m, r, user.id)]
    member_ids = [r.asset_id for r in rows]
    if not member_ids:
        return SubmitDraftsOut(
            updated=0, already_submitted=0, without_annotation=0
        )

    anns = list(
        db.scalars(
            select(Annotation).where(
                Annotation.dataset_id == dataset_id,
                Annotation.asset_id.in_(member_ids),
            )
        ).all()
    )
    by_asset = {a.asset_id: a for a in anns}
    updated = 0
    already = 0
    for aid in member_ids:
        ann = by_asset.get(aid)
        if ann is None:
            continue
        cur = normalize_ann_status(ann.status)
        if cur == STATUS_DRAFT:
            ann.status = target
            ann.rejected_at = None
            ann.updated_by = str(user.id)
            updated += 1
        elif is_ready(ann.status) or cur == STATUS_IN_REVIEW:
            already += 1
    without = len(member_ids) - len(by_asset)
    if updated:
        db.commit()
        from app.services.system_events import record_audit

        record_audit(
            action="annotation.submit_drafts",
            summary=f"批量提交草稿 {updated} 条→{target}（数据集 {ds.name}）",
            project_id=ds.project_id,
            actor_user_id=user.id,
            resource_type="dataset",
            resource_id=dataset_id,
            detail={
                "updated": updated,
                "target": target,
                "already_submitted": already,
            },
        )
    logger.info(
        "annotations_promote_drafts dataset_id=%s target=%s updated=%s already=%s without=%s",
        dataset_id,
        target,
        updated,
        already,
        without,
    )
    return SubmitDraftsOut(
        updated=updated,
        already_submitted=already,
        without_annotation=without,
    )
