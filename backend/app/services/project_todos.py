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
    STATUS_DRAFT,
    STATUS_IN_REVIEW,
    normalize_ann_status,
    normalize_review_mode,
)
from app.services.assignment import is_project_owner

TodoKind = Literal["annotate_mine", "reject_mine", "review"]

_KIND_ORDER = {"reject_mine": 0, "annotate_mine": 1, "review": 2}


@dataclass(frozen=True)
class TodoItem:
    kind: TodoKind
    summary: str
    count: int
    dataset_id: UUID
    dataset_name: str
    href: str
    # 该聚合下「进入当前待办态」的最近时间；无可靠字段时为 None
    arrived_at: datetime | None


def _later(a: datetime | None, b: datetime | None) -> datetime | None:
    if a is None:
        return b
    if b is None:
        return a
    return a if a >= b else b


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

    # 本用户被分配的成员
    mine_rows = list(
        db.scalars(
            select(DatasetAsset).where(
                DatasetAsset.dataset_id.in_(ds_ids),
                DatasetAsset.assignee_user_id == user_id,
            )
        ).all()
    )
    mine_by_ds: dict[UUID, list[UUID]] = {}
    for row in mine_rows:
        mine_by_ds.setdefault(row.dataset_id, []).append(row.asset_id)

    mine_asset_ids = [a for ids in mine_by_ds.values() for a in ids]
    ann_by_pair: dict[tuple[UUID, UUID], Annotation] = {}
    if mine_asset_ids:
        for ann in db.scalars(
            select(Annotation).where(
                Annotation.dataset_id.in_(ds_ids),
                Annotation.asset_id.in_(mine_asset_ids),
            )
        ).all():
            ann_by_pair[(ann.dataset_id, ann.asset_id)] = ann

    items: list[TodoItem] = []

    want_annotate = kind is None or kind == "annotate_mine"
    want_reject = kind is None or kind == "reject_mine"
    if want_annotate or want_reject:
        for ds_id, asset_ids in mine_by_ds.items():
            ds = ds_by_id[ds_id]
            annotate_n = 0
            reject_n = 0
            annotate_arrived: datetime | None = None
            reject_arrived: datetime | None = None
            for aid in asset_ids:
                ann = ann_by_pair.get((ds_id, aid))
                if ann is None:
                    annotate_n += 1
                    # 尚无标注记录：无显式「进入待标」时间，不猜测
                    continue
                st = normalize_ann_status(ann.status)
                if st == STATUS_DRAFT and ann.rejected_at is not None:
                    reject_n += 1
                    reject_arrived = _later(reject_arrived, ann.rejected_at)
                elif st == STATUS_DRAFT or st is None:
                    annotate_n += 1
                    # 草稿：用标注创建时间作为进入待处理的近似
                    annotate_arrived = _later(annotate_arrived, ann.created_at)
                # in_review / ready：不算待我标注
            if want_annotate and annotate_n > 0:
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
                        arrived_at=annotate_arrived,
                    )
                )
            if want_reject and reject_n > 0:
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
                        arrived_at=reject_arrived,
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
            for ann in db.scalars(
                select(Annotation).where(
                    Annotation.dataset_id.in_(review_ids),
                    Annotation.status == STATUS_IN_REVIEW,
                )
            ).all():
                if normalize_ann_status(ann.status) != STATUS_IN_REVIEW:
                    continue
                counts[ann.dataset_id] = counts.get(ann.dataset_id, 0) + 1
                # 待审：用 updated_at（交审写入 in_review 时更新）
                arrived[ann.dataset_id] = _later(
                    arrived.get(ann.dataset_id), ann.updated_at
                )
            for ds in review_ds:
                n = counts.get(ds.id, 0)
                if n <= 0:
                    continue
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
                    )
                )

    items.sort(
        key=lambda t: (
            _KIND_ORDER.get(t.kind, 99),
            # 无时间的排后；有时间则新到在前
            0 if t.arrived_at is not None else 1,
            -(t.arrived_at.timestamp() if t.arrived_at else 0),
            -t.count,
            t.dataset_name,
        )
    )
    return items
