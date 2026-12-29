"""工作区标注来源与三个时间：显式字段，禁止旁路猜测。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any, Literal
from uuid import UUID, uuid4

from app.core.errors import ValidationAppError
from app.models.annotation import Annotation
from app.services.ann_status import STATUS_IN_REVIEW, STATUS_READY, STATUS_REJECTED

ShapeOrigin = Literal["manual", "assist", "import"]
ORIGINS: frozenset[str] = frozenset({"manual", "assist", "import"})

ImageOrigin = Literal[
    "unlabeled",
    "empty",
    "manual",
    "assist",
    "import",
    "mixed",
    "unknown",
]


def _now() -> datetime:
    return datetime.now(timezone.utc)


def parse_shape_id(raw: Any) -> str | None:
    if raw is None or raw == "":
        return None
    try:
        return str(UUID(str(raw)))
    except (TypeError, ValueError):
        return None


def attach_item_provenance(
    raw: dict[str, Any],
    item: dict[str, Any],
    *,
    index: int,
) -> dict[str, Any]:
    """校验并透传来源字段；缺 id 时生成。缺 origin 时保持缺失（旧数据）。"""
    sid = parse_shape_id(raw.get("id"))
    if raw.get("id") not in (None, "") and sid is None:
        raise ValidationAppError(f"shapes.items[{index}].id 须为 UUID")
    item["id"] = sid or str(uuid4())

    origin_raw = raw.get("origin")
    if origin_raw in (None, ""):
        item.pop("origin", None)
        item.pop("assistModelId", None)
        item.pop("assistModelName", None)
        return item

    origin = str(origin_raw).strip()
    if origin not in ORIGINS:
        raise ValidationAppError(
            f"shapes.items[{index}].origin 须为 manual / assist / import"
        )
    item["origin"] = origin
    if origin == "assist":
        mid = raw.get("assistModelId")
        mname = raw.get("assistModelName")
        item["assistModelId"] = (
            str(mid).strip() if mid not in (None, "") else None
        )
        name = str(mname).strip() if mname not in (None, "") else None
        item["assistModelName"] = name
        if not item["assistModelId"] and not item["assistModelName"]:
            raise ValidationAppError(
                f"shapes.items[{index}] origin=assist 须带模型 id 或显示名"
            )
    else:
        if raw.get("assistModelId") not in (None, "") or raw.get(
            "assistModelName"
        ) not in (None, ""):
            raise ValidationAppError(
                f"shapes.items[{index}] 非自动标注不得填写模型字段"
            )
        item.pop("assistModelId", None)
        item.pop("assistModelName", None)
    return item


def stamp_item(
    item: dict[str, Any],
    origin: ShapeOrigin,
    *,
    model_id: str | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    out = dict(item)
    if not parse_shape_id(out.get("id")):
        out["id"] = str(uuid4())
    out["origin"] = origin
    if origin == "assist":
        mid = (model_id or "").strip() or None
        name = (model_name or "").strip() or None
        if not mid and not name:
            raise ValidationAppError("自动标注须带模型 id 或显示名")
        out["assistModelId"] = mid
        out["assistModelName"] = name or mid
    else:
        out.pop("assistModelId", None)
        out.pop("assistModelName", None)
    return out


def stamp_shapes(
    shapes: dict[str, Any],
    origin: ShapeOrigin,
    *,
    model_id: str | None = None,
    model_name: str | None = None,
) -> dict[str, Any]:
    items = list((shapes or {}).get("items") or [])
    stamped = [
        stamp_item(it, origin, model_id=model_id, model_name=model_name)
        if isinstance(it, dict)
        else it
        for it in items
    ]
    return {**(shapes or {}), "items": stamped}


def merge_put_origins(
    existing_shapes: dict[str, Any] | None,
    incoming_shapes: dict[str, Any],
) -> dict[str, Any]:
    """PUT：已有 id 保留库内来源；新条强制 manual。"""
    existing_items = []
    if isinstance(existing_shapes, dict):
        raw_items = existing_shapes.get("items") or []
        if isinstance(raw_items, list):
            existing_items = [it for it in raw_items if isinstance(it, dict)]
    by_id: dict[str, dict[str, Any]] = {}
    for it in existing_items:
        sid = parse_shape_id(it.get("id"))
        if sid:
            by_id[sid] = it

    merged: list[dict[str, Any]] = []
    for it in incoming_shapes.get("items") or []:
        if not isinstance(it, dict):
            continue
        row = dict(it)
        sid = parse_shape_id(row.get("id")) or str(uuid4())
        row["id"] = sid
        prev = by_id.get(sid)
        if prev is not None:
            prev_origin = prev.get("origin")
            if prev_origin in ORIGINS:
                row["origin"] = prev_origin
                if prev_origin == "assist":
                    row["assistModelId"] = prev.get("assistModelId")
                    row["assistModelName"] = prev.get("assistModelName")
                else:
                    row.pop("assistModelId", None)
                    row.pop("assistModelName", None)
            else:
                row.pop("origin", None)
                row.pop("assistModelId", None)
                row.pop("assistModelName", None)
        else:
            row["origin"] = "manual"
            row.pop("assistModelId", None)
            row.pop("assistModelName", None)
        merged.append(row)
    return {**incoming_shapes, "items": merged}


def items_have_assist(shapes: dict[str, Any] | None) -> bool:
    if not isinstance(shapes, dict):
        return False
    items = shapes.get("items") or []
    if not isinstance(items, list):
        return False
    return any(
        isinstance(it, dict) and it.get("origin") == "assist" for it in items
    )


def derive_image_origin(
    *,
    has_annotation: bool,
    shapes: dict[str, Any] | None,
) -> tuple[ImageOrigin, list[str]]:
    if not has_annotation:
        return "unlabeled", []
    items = []
    if isinstance(shapes, dict) and isinstance(shapes.get("items"), list):
        items = [it for it in shapes["items"] if isinstance(it, dict)]
    if not items:
        return "empty", []
    origins: set[str] = set()
    models: list[str] = []
    seen_models: set[str] = set()
    missing = False
    for it in items:
        origin = it.get("origin")
        if origin not in ORIGINS:
            missing = True
            continue
        origins.add(str(origin))
        if origin == "assist":
            name = (it.get("assistModelName") or it.get("assistModelId") or "").strip()
            if name and name not in seen_models:
                seen_models.add(name)
                models.append(name)
    if missing and not origins:
        return "unknown", []
    if missing or len(origins) > 1:
        return "mixed", models
    only = next(iter(origins))
    return only, models  # type: ignore[return-value]


def apply_submit_timestamps(
    ann: Annotation,
    *,
    status: str,
    user_id: str,
    now: datetime | None = None,
) -> None:
    ts = now or _now()
    if status == STATUS_IN_REVIEW:
        ann.annotated_at = ts
        ann.annotated_by = user_id
        return
    if status == STATUS_READY:
        ann.annotated_at = ts
        ann.annotated_by = user_id
        ann.approved_at = ts
        ann.approved_by = user_id
        return
    if status == STATUS_REJECTED:
        return


def apply_approve_timestamps(
    ann: Annotation,
    *,
    user_id: str,
    now: datetime | None = None,
) -> None:
    ts = now or _now()
    ann.approved_at = ts
    ann.approved_by = user_id


def apply_import_ready(
    ann: Annotation,
    *,
    shapes: dict[str, Any],
    user_id: str,
) -> None:
    """导入 / 服务器加载：几何 origin=import，直接就绪时写标注与通过时间。"""
    ann.shapes = stamp_shapes(shapes, "import")
    ann.status = STATUS_READY
    ann.updated_by = user_id
    apply_submit_timestamps(ann, status=STATUS_READY, user_id=user_id)


def apply_manual_ready(
    ann: Annotation,
    *,
    shapes: dict[str, Any],
    user_id: str,
) -> None:
    """视频分类采样等人工写入：origin=manual，并记标注/通过时间。"""
    ann.shapes = stamp_shapes(shapes, "manual")
    ann.status = STATUS_READY
    ann.updated_by = user_id
    apply_submit_timestamps(ann, status=STATUS_READY, user_id=user_id)


def iso_or_none(value: datetime | None) -> str | None:
    if value is None:
        return None
    return value.isoformat()


def parse_iso(raw: Any) -> datetime | None:
    if raw in (None, ""):
        return None
    if isinstance(raw, datetime):
        return raw
    text = str(raw).strip()
    if not text:
        return None
    if text.endswith("Z"):
        text = text[:-1] + "+00:00"
    try:
        return datetime.fromisoformat(text)
    except ValueError:
        return None


def freeze_annotation_times(ann: Annotation | None) -> dict[str, Any]:
    if ann is None:
        return {
            "annotatedAt": None,
            "annotatedBy": None,
            "approvedAt": None,
            "approvedBy": None,
            "rejectedAt": None,
            "rejectedBy": None,
            "rejectReason": None,
        }
    return {
        "annotatedAt": iso_or_none(ann.annotated_at),
        "annotatedBy": ann.annotated_by,
        "approvedAt": iso_or_none(ann.approved_at),
        "approvedBy": ann.approved_by,
        "rejectedAt": iso_or_none(ann.rejected_at),
        "rejectedBy": ann.rejected_by,
        "rejectReason": ann.reject_reason,
    }


def restore_annotation_times(ann: Annotation, entry: dict[str, Any]) -> None:
    """缺字段的旧快照保持空，不用 updated_at 补全。"""
    ann.annotated_at = parse_iso(entry.get("annotatedAt"))
    by = entry.get("annotatedBy")
    ann.annotated_by = str(by) if by not in (None, "") else None
    ann.approved_at = parse_iso(entry.get("approvedAt"))
    aby = entry.get("approvedBy")
    ann.approved_by = str(aby) if aby not in (None, "") else None
    ann.rejected_at = parse_iso(entry.get("rejectedAt"))
    rby = entry.get("rejectedBy")
    ann.rejected_by = str(rby) if rby not in (None, "") else None
    reason = entry.get("rejectReason")
    ann.reject_reason = str(reason) if reason not in (None, "") else None


def apply_reject_timestamps(
    ann: Annotation,
    *,
    user_id: str,
    reason: str | None,
    now: datetime | None = None,
    reason_max: int = 2000,
) -> None:
    ts = now or _now()
    ann.status = STATUS_REJECTED
    ann.rejected_at = ts
    ann.rejected_by = user_id
    text = (reason or "").strip() or None
    if text and len(text) > reason_max:
        text = text[:reason_max]
    ann.reject_reason = text
    ann.updated_by = user_id
