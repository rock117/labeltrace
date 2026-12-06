"""工作标注 status：draft | in_review | ready（发版只认 ready）。"""

from __future__ import annotations

from typing import Literal

AnnStatus = Literal["draft", "in_review", "ready"]
ReviewMode = Literal["off", "on"]

STATUS_DRAFT = "draft"
STATUS_IN_REVIEW = "in_review"
STATUS_READY = "ready"

REVIEW_OFF = "off"
REVIEW_ON = "on"

_LEGACY_READY = frozenset({"ready", "submitted"})


def normalize_ann_status(raw: str | None) -> AnnStatus | None:
    """库内/快照值 → 规范 status；submitted 视为 ready。"""
    if raw is None or raw == "":
        return None
    if raw in _LEGACY_READY:
        return STATUS_READY
    if raw in (STATUS_DRAFT, STATUS_IN_REVIEW):
        return raw  # type: ignore[return-value]
    return None


def is_ready(status: str | None) -> bool:
    return normalize_ann_status(status) == STATUS_READY


def normalize_review_mode(raw: str | None) -> ReviewMode:
    if raw == REVIEW_ON:
        return REVIEW_ON
    return REVIEW_OFF


def complete_status_for_mode(review_mode: str | None) -> AnnStatus:
    """交本张 / 切图自动保存的目标态。"""
    if normalize_review_mode(review_mode) == REVIEW_ON:
        return STATUS_IN_REVIEW
    return STATUS_READY


def promote_draft_target(review_mode: str | None) -> AnnStatus:
    """批量推进 draft 的目标态。"""
    return complete_status_for_mode(review_mode)
