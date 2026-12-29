"""数据集成员筛选：与 GET …/datasets/{id}/assets 同一套条件，供批量范围复用。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.annotation import Annotation
from app.models.asset import Asset
from app.models.assist_suggestion import AssistSuggestion
from app.models.dataset_asset import DatasetAsset
from app.models.membership import Membership
from app.services.ann_status import coerce_ann_status
from app.services.annotation_provenance import items_have_assist
from app.services.assignment import must_list_mine_only

AnnStatusFilter = Literal[
    "all",
    "none",
    "in_review",
    "rejected",
    "ready",
    "submitted",
    "ready_empty",
    "todo_annotate",
    "draft",
]
AssistFilter = Literal["all", "suggestion", "shapes"]
SourceKind = Literal["upload", "ingest", "import", "extract"]


@dataclass(frozen=True, slots=True)
class MemberListFilter:
    """与成员列表 Query 对齐的筛选（AND 联合）。"""

    mine: bool = False
    assignee: str | None = None
    ann_status: AnnStatusFilter = "all"
    assist: AssistFilter = "all"
    source_kind: SourceKind | None = None
    extract_job_id: UUID | None = None
    import_id: UUID | None = None
    class_id: UUID | None = None
    frame_index_min: int | None = None
    frame_index_max: int | None = None


def _ann_status_of(
    raw: tuple[str, bool, bool] | None,
) -> Literal["in_review", "rejected", "ready"] | None:
    if raw is None:
        return None
    st, _has_shapes, has_rej = raw
    fake_at = datetime.now(timezone.utc) if has_rej else None
    return coerce_ann_status(st, rejected_at=fake_at)


def _member_status_key(
    ann_status: Literal["in_review", "rejected", "ready"] | None,
) -> Literal["none", "in_review", "rejected", "ready"]:
    if ann_status == "ready":
        return "ready"
    if ann_status == "in_review":
        return "in_review"
    if ann_status == "rejected":
        return "rejected"
    return "none"


def resolve_member_asset_ids(
    db: Session,
    dataset_id: UUID,
    *,
    user_id: str,
    membership: Membership,
    filt: MemberListFilter,
) -> list[UUID]:
    """返回匹配筛选的成员 asset_id 列表（顺序与成员表扫描一致，未分页）。"""
    force_mine = must_list_mine_only(membership)
    filter_mine = force_mine or filt.mine
    q = select(DatasetAsset).where(DatasetAsset.dataset_id == dataset_id)
    if filter_mine:
        q = q.where(DatasetAsset.assignee_user_id == user_id)
    elif filt.assignee == "unassigned":
        q = q.where(DatasetAsset.assignee_user_id.is_(None))
    elif filt.assignee:
        q = q.where(DatasetAsset.assignee_user_id == filt.assignee)

    need_frame_range = (
        filt.frame_index_min is not None or filt.frame_index_max is not None
    )
    need_asset_join = bool(
        filt.source_kind
        or filt.extract_job_id
        or filt.import_id
        or need_frame_range
    )
    if need_asset_join:
        q = q.join(Asset, Asset.id == DatasetAsset.asset_id)
        if filt.extract_job_id is not None:
            q = q.where(Asset.extract_job_id == filt.extract_job_id)
        elif filt.source_kind == "extract":
            q = q.where(
                Asset.media_kind == "frame",
                Asset.extract_job_id.is_not(None),
            )
        elif filt.source_kind == "upload":
            q = q.where(Asset.origin == "upload", Asset.media_kind == "image")
        elif filt.source_kind == "ingest":
            q = q.where(Asset.origin == "ingest", Asset.media_kind == "image")
        elif filt.source_kind == "import":
            q = q.where(Asset.origin == "import")
            if filt.import_id is not None:
                q = q.where(Asset.import_id == filt.import_id)
        elif filt.import_id is not None:
            q = q.where(
                Asset.origin == "import", Asset.import_id == filt.import_id
            )
        if need_frame_range:
            q = q.where(Asset.frame_index.is_not(None))
            if filt.frame_index_min is not None:
                q = q.where(Asset.frame_index >= filt.frame_index_min)
            if filt.frame_index_max is not None:
                q = q.where(Asset.frame_index <= filt.frame_index_max)

    rows = list(db.scalars(q).all())
    asset_ids = [r.asset_id for r in rows]
    status_map: dict[UUID, tuple[str, bool, bool]] = {}
    items_by_asset: dict[UUID, list] = {}
    suggest_ids: set[UUID] = set()
    if asset_ids:
        for ann in db.scalars(
            select(Annotation).where(
                Annotation.dataset_id == dataset_id,
                Annotation.asset_id.in_(asset_ids),
            )
        ).all():
            items = (ann.shapes or {}).get("items") or []
            if not isinstance(items, list):
                items = []
            items_by_asset[ann.asset_id] = items
            coerced = coerce_ann_status(
                ann.status, rejected_at=ann.rejected_at
            )
            rejected = coerced == "rejected"
            status_map[ann.asset_id] = (
                ann.status or "",
                bool(items),
                rejected,
            )
        for sug in db.scalars(
            select(AssistSuggestion).where(
                AssistSuggestion.dataset_id == dataset_id,
                AssistSuggestion.asset_id.in_(asset_ids),
            )
        ).all():
            if sug.items:
                suggest_ids.add(sug.asset_id)

    want = "ready" if filt.ann_status == "submitted" else filt.ann_status
    assist_want = filt.assist or "all"
    out: list[UUID] = []
    for r in rows:
        raw = status_map.get(r.asset_id)
        has_shapes = bool(raw[1]) if raw is not None else False
        st = _ann_status_of(raw)
        key = _member_status_key(st)
        has_sug = r.asset_id in suggest_ids
        has_assist = items_have_assist(
            {"items": items_by_asset.get(r.asset_id) or []}
        )
        rejected_flag = key == "rejected"

        if want == "ready_empty":
            if key != "ready" or has_shapes:
                continue
        elif want == "todo_annotate":
            if key != "none":
                continue
        elif want == "draft":
            continue
        elif want == "rejected":
            if not rejected_flag:
                continue
        elif want != "all" and key != want:
            continue
        if assist_want == "suggestion" and not has_sug:
            continue
        if assist_want == "shapes" and not has_assist:
            continue
        if filt.class_id is not None:
            want_cid = str(filt.class_id)
            items = items_by_asset.get(r.asset_id) or []
            if not any(
                isinstance(it, dict) and str(it.get("classId") or "") == want_cid
                for it in items
            ):
                continue
        out.append(r.asset_id)
    return out
