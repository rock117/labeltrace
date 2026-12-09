"""检测/分类类名 → 数据集 classId。"""

from __future__ import annotations

from typing import Any
from uuid import UUID

# 过短的 hint 不做后缀模糊，避免 "yb"/"y" 误撞词表
_MIN_FUZZY_LEN = 4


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
    """精确匹配；较长名字允许唯一后缀命中（chameleon ↔ African chameleon）。

    匹配失败返回 classId=None，由调用方拒绝采纳，不得静默改派其它类。
    """
    hint = (class_name or "").strip()
    if not hint:
        return None, ""
    key = hint.lower()
    cid = name_to_id.get(key)
    if cid is not None:
        return cid, hint

    if len(key) < _MIN_FUZZY_LEN:
        return None, hint

    hits: list[UUID] = []
    seen: set[UUID] = set()
    for name, nid in name_to_id.items():
        # 仅允许「词表名以 hint 结尾」或「hint 以较长词表名结尾」且两侧都够长
        if len(name) < _MIN_FUZZY_LEN:
            continue
        if name.endswith(key) or (len(key) >= len(name) and key.endswith(name)):
            if nid not in seen:
                seen.add(nid)
                hits.append(nid)
    if len(hits) == 1:
        return hits[0], hint
    return None, hint
