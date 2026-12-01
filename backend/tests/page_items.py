"""分页列表响应统一取 items（兼容旧测试写法）。"""

from __future__ import annotations

from typing import Any


def page_items(payload: Any) -> list:
    """HTTP JSON 或已解析 dict/list → 列表行。"""
    if hasattr(payload, "json") and callable(payload.json):
        payload = payload.json()
    if isinstance(payload, dict) and "items" in payload:
        return list(payload["items"])
    if isinstance(payload, list):
        return payload
    raise AssertionError(f"期望分页 items 或 list，收到: {type(payload)!r}")
