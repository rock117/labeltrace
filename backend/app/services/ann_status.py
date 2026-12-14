"""工作标注 status：in_review | rejected | ready（发版只认 ready）。

无工作标注记录 = 未处理（不是库内 status）。
历史 draft：有 rejected_at → rejected，否则 → ready（读兼容；迁移应已改写）。
历史 submitted → ready。
"""

from __future__ import annotations

from datetime import datetime
from typing import Literal

AnnStatus = Literal["in_review", "rejected", "ready"]
ReviewMode = Literal["off", "on"]

STATUS_IN_REVIEW = "in_review"
STATUS_REJECTED = "rejected"
STATUS_READY = "ready"

REVIEW_OFF = "off"
REVIEW_ON = "on"

_LEGACY_READY = frozenset({"ready", "submitted"})


def normalize_ann_status(raw: str | None) -> AnnStatus | None:
    """库内/快照值 → 规范 status（不含 draft 遗留推断，见 coerce_ann_status）。"""
    if raw is None or raw == "":
        return None
    if raw in _LEGACY_READY:
        return STATUS_READY
    if raw == STATUS_IN_REVIEW:
        return STATUS_IN_REVIEW
    if raw == STATUS_REJECTED:
        return STATUS_REJECTED
    return None


def coerce_ann_status(
    raw: str | None,
    *,
    rejected_at: datetime | None = None,
) -> AnnStatus | None:
    """读路径：含历史 draft 推断。"""
    if raw == "draft":
        return STATUS_REJECTED if rejected_at is not None else STATUS_READY
    return normalize_ann_status(raw)


def is_ready(status: str | None) -> bool:
    return coerce_ann_status(status) == STATUS_READY


def normalize_review_mode(raw: str | None) -> ReviewMode:
    if raw == REVIEW_ON:
        return REVIEW_ON
    return REVIEW_OFF


def complete_status_for_mode(
    review_mode: str | None,
    *,
    as_owner: bool = False,
) -> AnnStatus:
    """交本张 / 切图自动保存的目标态。

    审核开启时：标注员 → in_review；负责人自己标注 → ready（免自审）。
    """
    if normalize_review_mode(review_mode) == REVIEW_ON and not as_owner:
        return STATUS_IN_REVIEW
    return STATUS_READY


def promote_batch_target(
    review_mode: str | None,
    *,
    as_owner: bool = False,
) -> AnnStatus:
    """批量交审/提交：驳回待改 → 下一站（与交本张一致）。"""
    return complete_status_for_mode(review_mode, as_owner=as_owner)


# 兼容旧名
promote_draft_target = promote_batch_target
