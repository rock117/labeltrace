"""检测/分类类名 → 数据集 classId。"""

from __future__ import annotations

from typing import Any
from uuid import UUID


def build_name_to_class_id(
    classes: list[dict[str, Any]] | list[Any],
) -> dict[str, UUID]:
    """classes: [{id,name},…] 或 ORM 行。大小写不敏感。"""
    out: dict[str, UUID] = {}
    for c in classes:
        if isinstance(c, dict):
            cid = c.get("id")
            name = c.get("name")
        else:
            cid = getattr(c, "id", None)
            name = getattr(c, "name", None)
        if cid is None or not name:
            continue
        key = str(name).strip().lower()
        if not key:
            continue
        out[key] = UUID(str(cid))
    return out


def map_detection_class(
    class_name: str,
    name_to_id: dict[str, UUID],
) -> tuple[UUID | None, str]:
    """精确匹配；失败时若唯一后缀/包含命中则采用（兼容 chameleon ↔ African chameleon）。"""
    hint = (class_name or "").strip()
    if not hint:
        return None, ""
    key = hint.lower()
    cid = name_to_id.get(key)
    if cid is not None:
        return cid, hint

    hits: list[UUID] = []
    seen: set[UUID] = set()
    for name, nid in name_to_id.items():
        if name == key or name.endswith(key) or key.endswith(name):
            if nid not in seen:
                seen.add(nid)
                hits.append(nid)
    if len(hits) == 1:
        return hits[0], hint
    return None, hint
