"""项目待办：由 assignee + annotation status / rejected_at 派生，不落独立表。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Literal
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import WRITE_ROLES, has_any_role
from app.models.annotation import Annotation
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.models.membership import Membership
from app.services.ann_status import (
    STATUS_IN_REVIEW,
    STATUS_REJECTED,
    coerce_ann_status,
    normalize_review_mode,
)
from app.services.assignment import is_project_owner, usernames_for_ids

TodoKind = Literal["annotate_mine", "reject_mine", "review"]
FromKind = Literal["assign", "reject", "submit"]

_KIND_ORDER = {"reject_mine": 0, "annotate_mine": 1, "review": 2}


@dataclass(frozen=True)
class TodoItem:
    kind: TodoKind
    summary: str
    count: int
    dataset_id: UUID
    dataset_name: str
    href: str
    # 该聚合下进入当前待办态的最近时间
    arrived_at: datetime | None
    # 与最新 arrived_at 对应的来源人（指派/驳回/交审）
    from_kind: FromKind | None
    from_user_id: str | None
    from_username: str | None


def _later(
    cur_at: datetime | None,
    cur_uid: str | None,
    new_at: datetime | None,
    new_uid: str | None,
) -> tuple[datetime | None, str | None]:
    """取较新时间，并带回对应 actor。"""
    if new_at is None:
        return cur_at, cur_uid
    if cur_at is None or new_at >= cur_at:
        return new_at, new_uid
    return cur_at, cur_uid


def list_project_todos(
    db: Session,
    *,
    project_id: UUID,
    membership: Membership,
    user_id: str,
    kind: TodoKind | None = None,
) -> list[TodoItem]:
    """按角色聚合待办；viewer / 无写权限返回空。"""
    if not has_any_role(membership, WRITE_ROLES):
        return []

    datasets = list(
        db.scalars(select(Dataset).where(Dataset.project_id == project_id)).all()
    )
    if not datasets:
        return []

    ds_ids = [d.id for d in datasets]
    ds_by_id = {d.id: d for d in datasets}
    owner = is_project_owner(membership)

    mine_rows = list(
        db.scalars(
            select(DatasetAsset).where(
                DatasetAsset.dataset_id.in_(ds_ids),
                DatasetAsset.assignee_user_id == user_id,
            )
        ).all()
    )
    mine_by_ds: dict[UUID, list[DatasetAsset]] = {}
    for row in mine_rows:
        mine_by_ds.setdefault(row.dataset_id, []).append(row)

    mine_asset_ids = [r.asset_id for rows in mine_by_ds.values() for r in rows]
    ann_by_pair: dict[tuple[UUID, UUID], Annotation] = {}
    if mine_asset_ids:
        for ann in db.scalars(
            select(Annotation).where(
                Annotation.dataset_id.in_(ds_ids),
                Annotation.asset_id.in_(mine_asset_ids),
            )
        ).all():
            ann_by_pair[(ann.dataset_id, ann.asset_id)] = ann

    actor_ids: set[str] = set()
    items: list[TodoItem] = []

    want_annotate = kind is None or kind == "annotate_mine"
    want_reject = kind is None or kind == "reject_mine"
    if want_annotate or want_reject:
        for ds_id, rows in mine_by_ds.items():
            ds = ds_by_id[ds_id]
            annotate_n = 0
            reject_n = 0
            annotate_at: datetime | None = None
            annotate_by: str | None = None
            reject_at: datetime | None = None
            reject_by: str | None = None
            for mem in rows:
                ann = ann_by_pair.get((ds_id, mem.asset_id))
                if ann is None:
                    annotate_n += 1
                    annotate_at, annotate_by = _later(
                        annotate_at,
                        annotate_by,
                        mem.assigned_at,
                        mem.assigned_by_user_id,
                    )
                    continue
                st = coerce_ann_status(
                    ann.status, rejected_at=ann.rejected_at
                )
                if st == STATUS_REJECTED:
                    reject_n += 1
                    reject_at, reject_by = _later(
                        reject_at,
                        reject_by,
                        ann.rejected_at,
                        ann.rejected_by,
                    )
                # 有标注且非驳回：不算「待标注」（待审/就绪已处理）
            if want_annotate and annotate_n > 0:
                if annotate_by:
                    actor_ids.add(annotate_by)
                items.append(
                    TodoItem(
                        kind="annotate_mine",
                        summary=f"数据集「{ds.name}」· {annotate_n} 张待你标注",
                        count=annotate_n,
                        dataset_id=ds_id,
                        dataset_name=ds.name,
                        href=(
                            f"annotate?dataset={ds_id}"
                            f"&scope=mine&filter=todo_annotate"
                        ),
                        arrived_at=annotate_at,
                        from_kind="assign" if annotate_by else None,
                        from_user_id=annotate_by,
                        from_username=None,
                    )
                )
            if want_reject and reject_n > 0:
                if reject_by:
                    actor_ids.add(reject_by)
                items.append(
                    TodoItem(
                        kind="reject_mine",
                        summary=f"数据集「{ds.name}」· {reject_n} 张驳回待改",
                        count=reject_n,
                        dataset_id=ds_id,
                        dataset_name=ds.name,
                        href=(
                            f"annotate?dataset={ds_id}"
                            f"&scope=mine&filter=rejected"
                        ),
                        arrived_at=reject_at,
                        from_kind="reject" if reject_by else None,
                        from_user_id=reject_by,
                        from_username=None,
                    )
                )

    if owner and (kind is None or kind == "review"):
        review_ds = [
            d for d in datasets if normalize_review_mode(d.review_mode) == "on"
        ]
        if review_ds:
            review_ids = [d.id for d in review_ds]
            counts: dict[UUID, int] = {d.id: 0 for d in review_ds}
            arrived: dict[UUID, datetime | None] = {d.id: None for d in review_ds}
            by_uid: dict[UUID, str | None] = {d.id: None for d in review_ds}
            for ann in db.scalars(
                select(Annotation).where(
                    Annotation.dataset_id.in_(review_ids),
                    Annotation.status == STATUS_IN_REVIEW,
                )
            ).all():
                if coerce_ann_status(ann.status) != STATUS_IN_REVIEW:
                    continue
                counts[ann.dataset_id] = counts.get(ann.dataset_id, 0) + 1
                # 待审：交审人 = updated_by；时间 = updated_at
                arrived[ann.dataset_id], by_uid[ann.dataset_id] = _later(
                    arrived.get(ann.dataset_id),
                    by_uid.get(ann.dataset_id),
                    ann.updated_at,
                    ann.updated_by,
                )
            for ds in review_ds:
                n = counts.get(ds.id, 0)
                if n <= 0:
                    continue
                uid = by_uid.get(ds.id)
                if uid:
                    actor_ids.add(uid)
                items.append(
                    TodoItem(
                        kind="review",
                        summary=f"数据集「{ds.name}」· {n} 张待你审核",
                        count=n,
                        dataset_id=ds.id,
                        dataset_name=ds.name,
                        href=(
                            f"annotate?dataset={ds.id}"
                            f"&scope=all&filter=in_review"
                        ),
                        arrived_at=arrived.get(ds.id),
                        from_kind="submit" if uid else None,
                        from_user_id=uid,
                        from_username=None,
                    )
                )

    names = usernames_for_ids(db, list(actor_ids))
    filled: list[TodoItem] = []
    for it in items:
        uname = names.get(it.from_user_id) if it.from_user_id else None
        filled.append(
            TodoItem(
                kind=it.kind,
                summary=it.summary,
                count=it.count,
                dataset_id=it.dataset_id,
                dataset_name=it.dataset_name,
                href=it.href,
                arrived_at=it.arrived_at,
                from_kind=it.from_kind,
                from_user_id=it.from_user_id,
                from_username=uname,
            )
        )

    filled.sort(
        key=lambda t: (
            _KIND_ORDER.get(t.kind, 99),
            0 if t.arrived_at is not None else 1,
            -(t.arrived_at.timestamp() if t.arrived_at else 0),
            -t.count,
            t.dataset_name,
        )
    )
    return filled
