"""标注 PUT/GET / 审核通过驳回 / 批量交审与批量审核。"""

from __future__ import annotations

from datetime import datetime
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
    STATUS_IN_REVIEW,
    STATUS_READY,
    STATUS_REJECTED,
    coerce_ann_status,
    is_ready,
    normalize_ann_status,
    normalize_review_mode,
    promote_batch_target,
)
from app.services.annotation_provenance import (
    apply_approve_timestamps,
    apply_reject_timestamps,
    apply_submit_timestamps,
    merge_put_origins,
)
from app.services.assignment import (
    can_annotate_member,
    is_project_owner,
    require_can_annotate,
)

router = APIRouter(tags=["annotations"])
logger = get_logger("labeltrace.api.annotations")

_REASON_MAX = 2000


class AnnotationPut(BaseModel):
    shapes: dict[str, Any] = Field(
        ...,
        description='{"format":"xyxy_abs","items":[...]}',
    )
    # submitted=ready 兼容；draft 已废弃（请求会被拒绝）
    status: Literal["in_review", "rejected", "ready", "submitted"] = "ready"


class AnnotationOut(BaseModel):
    dataset_id: UUID
    asset_id: UUID
    shapes: dict[str, Any]
    status: str
    rejected_at: datetime | None = None
    rejected_by: str | None = None
    reject_reason: str | None = None
    annotated_at: datetime | None = None
    annotated_by: str | None = None
    approved_at: datetime | None = None
    approved_by: str | None = None
    updated_by: str
    updated_at: datetime | None = None


class BatchOut(BaseModel):
    updated: int
    already: int = 0
    # 兼容旧字段名
    already_submitted: int = 0
    without_annotation: int = 0


class RejectBody(BaseModel):
    reason: str | None = Field(None, max_length=_REASON_MAX)


def _empty_shapes() -> dict[str, Any]:
    return {"format": INTERNAL_FORMAT, "items": []}


def _out(ann: Annotation) -> AnnotationOut:
    st = coerce_ann_status(ann.status, rejected_at=ann.rejected_at) or STATUS_READY
    return AnnotationOut(
        dataset_id=ann.dataset_id,
        asset_id=ann.asset_id,
        shapes=ann.shapes,
        status=st,
        rejected_at=ann.rejected_at,
        rejected_by=ann.rejected_by,
        reject_reason=ann.reject_reason,
        annotated_at=ann.annotated_at,
        annotated_by=ann.annotated_by,
        approved_at=ann.approved_at,
        approved_by=ann.approved_by,
        updated_by=ann.updated_by,
        updated_at=ann.updated_at,
    )


def _apply_reject(
    ann: Annotation,
    *,
    user_id: str,
    reason: str | None,
) -> None:
    apply_reject_timestamps(
        ann, user_id=user_id, reason=reason, reason_max=_REASON_MAX
    )


def _resolve_write_status(
    *,
    requested: str,
    review_mode: str | None,
    owner: bool,
) -> str:
    if requested == "draft":
        raise ValidationAppError("已不再支持草稿状态，请交审或提交")
    st = normalize_ann_status(requested)
    if st is None:
        raise ValidationAppError(f"非法标注状态: {requested}")
    mode = normalize_review_mode(review_mode)
    if st == STATUS_REJECTED:
        if mode == "off":
            raise ValidationAppError("审核关闭时不可写入驳回态")
        return STATUS_REJECTED
    if st == STATUS_IN_REVIEW:
        if mode == "off":
            return STATUS_READY
        return STATUS_IN_REVIEW
    # ready
    if mode == "on" and not owner:
        raise ForbiddenError("审核开启时仅负责人可标记就绪，请交审待审")
    return STATUS_READY


def _member_scope(
    db: Session,
    *,
    dataset_id: UUID,
    m: Any,
    owner: bool,
    user_id: str,
) -> list[UUID]:
    rows = list(
        db.scalars(
            select(DatasetAsset).where(DatasetAsset.dataset_id == dataset_id)
        ).all()
    )
    if not owner:
        rows = [r for r in rows if can_annotate_member(m, r, user_id)]
    return [r.asset_id for r in rows]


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

    validated = get_registry().validate_shapes(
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
    shapes = merge_put_origins(ann.shapes if ann is not None else None, validated)
    prev_status = (
        coerce_ann_status(ann.status, rejected_at=ann.rejected_at)
        if ann is not None
        else None
    )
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
    if status == STATUS_REJECTED:
        apply_reject_timestamps(
            ann,
            user_id=user.id,
            reason=ann.reject_reason,
            reason_max=_REASON_MAX,
        )
    else:
        apply_submit_timestamps(ann, status=status, user_id=user.id)
    db.commit()
    db.refresh(ann)
    if status != prev_status:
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
        # updated_at=null → 前端视为未处理；status 占位 ready 无业务含义
        return AnnotationOut(
            dataset_id=dataset_id,
            asset_id=asset_id,
            shapes=_empty_shapes(),
            status=STATUS_READY,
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
    cur = coerce_ann_status(ann.status, rejected_at=ann.rejected_at)
    if cur == STATUS_READY:
        return _out(ann)
    if cur != STATUS_IN_REVIEW and normalize_review_mode(ds.review_mode) == "on":
        raise ValidationAppError("仅待审标注可通过；请先交审")
    ann.status = STATUS_READY
    apply_approve_timestamps(ann, user_id=user.id)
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
    body: RejectBody | None = None,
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
    if coerce_ann_status(ann.status, rejected_at=ann.rejected_at) != STATUS_IN_REVIEW:
        raise ValidationAppError("仅待审标注可驳回")
    reason = body.reason if body else None
    _apply_reject(ann, user_id=user.id, reason=reason)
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
        detail={
            "asset_id": str(asset_id),
            "reason": (ann.reject_reason or "")[:200] or None,
        },
    )
    return _out(ann)


@router.post(
    "/datasets/{dataset_id}/annotations/submit-drafts",
    response_model=BatchOut,
    deprecated=True,
)
@router.post(
    "/datasets/{dataset_id}/annotations/submit-rejected",
    response_model=BatchOut,
)
def submit_rejected_batch(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BatchOut:
    """将可见范围内驳回待改（及遗留 draft）一次性交审/提交。"""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")

    owner = is_project_owner(m)
    target = promote_batch_target(
        getattr(ds, "review_mode", None),
        as_owner=owner,
    )
    member_ids = _member_scope(
        db, dataset_id=dataset_id, m=m, owner=owner, user_id=user.id
    )
    if not member_ids:
        return BatchOut(updated=0, already=0, without_annotation=0)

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
        cur = coerce_ann_status(ann.status, rejected_at=ann.rejected_at)
        # 驳回待改；遗留 draft 亦推进
        if cur == STATUS_REJECTED or ann.status == "draft":
            ann.status = target
            apply_submit_timestamps(ann, status=target, user_id=str(user.id))
            ann.updated_by = str(user.id)
            updated += 1
        elif is_ready(ann.status) or cur == STATUS_IN_REVIEW:
            already += 1
    without = len(member_ids) - len(by_asset)
    if updated:
        db.commit()
        from app.services.system_events import record_audit

        record_audit(
            action="annotation.submit_batch",
            summary=f"批量交审/提交 {updated} 条→{target}（数据集 {ds.name}）",
            project_id=ds.project_id,
            actor_user_id=user.id,
            resource_type="dataset",
            resource_id=dataset_id,
            detail={
                "updated": updated,
                "target": target,
                "already": already,
            },
        )
    logger.info(
        "annotations_submit_batch dataset_id=%s target=%s updated=%s already=%s without=%s",
        dataset_id,
        target,
        updated,
        already,
        without,
    )
    return BatchOut(
        updated=updated,
        already=already,
        already_submitted=already,
        without_annotation=without,
    )


@router.post(
    "/datasets/{dataset_id}/annotations/approve-in-review",
    response_model=BatchOut,
)
def approve_in_review_batch(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> BatchOut:
    """负责人：范围内全部待审 → 就绪。"""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not is_project_owner(m):
        raise ForbiddenError("仅负责人可批量通过")

    anns = list(
        db.scalars(
            select(Annotation).where(Annotation.dataset_id == dataset_id)
        ).all()
    )
    updated = 0
    already = 0
    for ann in anns:
        cur = coerce_ann_status(ann.status, rejected_at=ann.rejected_at)
        if cur == STATUS_IN_REVIEW:
            ann.status = STATUS_READY
            apply_approve_timestamps(ann, user_id=user.id)
            ann.updated_by = user.id
            updated += 1
        elif cur == STATUS_READY:
            already += 1
    if updated:
        db.commit()
        from app.services.system_events import record_audit

        record_audit(
            action="annotation.approve_batch",
            summary=f"批量通过待审 {updated} 条（数据集 {ds.name}）",
            project_id=ds.project_id,
            actor_user_id=user.id,
            resource_type="dataset",
            resource_id=dataset_id,
            detail={"updated": updated, "already": already},
        )
    logger.info(
        "annotations_approve_batch dataset_id=%s updated=%s already=%s",
        dataset_id,
        updated,
        already,
    )
    return BatchOut(updated=updated, already=already)


@router.post(
    "/datasets/{dataset_id}/annotations/reject-in-review",
    response_model=BatchOut,
)
def reject_in_review_batch(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    body: RejectBody | None = None,
) -> BatchOut:
    """负责人：范围内全部待审 → 驳回待改（可选同一原因）。"""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not is_project_owner(m):
        raise ForbiddenError("仅负责人可批量驳回")

    reason = body.reason if body else None
    anns = list(
        db.scalars(
            select(Annotation).where(Annotation.dataset_id == dataset_id)
        ).all()
    )
    updated = 0
    for ann in anns:
        cur = coerce_ann_status(ann.status, rejected_at=ann.rejected_at)
        if cur == STATUS_IN_REVIEW:
            _apply_reject(ann, user_id=user.id, reason=reason)
            updated += 1
    if updated:
        db.commit()
        from app.services.system_events import record_audit

        record_audit(
            action="annotation.reject_batch",
            summary=f"批量驳回待审 {updated} 条（数据集 {ds.name}）",
            project_id=ds.project_id,
            actor_user_id=user.id,
            resource_type="dataset",
            resource_id=dataset_id,
            detail={
                "updated": updated,
                "reason": (reason or "").strip()[:200] or None,
            },
        )
    logger.info(
        "annotations_reject_batch dataset_id=%s updated=%s",
        dataset_id,
        updated,
    )
    return BatchOut(updated=updated)
