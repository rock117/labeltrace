"""外部推理适配器注册表。新引擎：加模块 + 在此登记。"""

from __future__ import annotations

from typing import Any, Callable

AdapterFactory = Callable[..., Any]

_REGISTRY: dict[str, AdapterFactory] = {}


def register(name: str, factory: AdapterFactory) -> None:
    key = (name or "").strip().lower()
    if not key:
        raise ValueError("adapter name empty")
    _REGISTRY[key] = factory


def get_factory(name: str) -> AdapterFactory:
    key = (name or "").strip().lower()
    if key not in _REGISTRY:
        known = ", ".join(sorted(_REGISTRY)) or "(none)"
        raise KeyError(f"unknown adapter {name!r}; known: {known}")
    return _REGISTRY[key]


def load_builtin() -> None:
    from . import wevisone_vl  # noqa: F401


def list_adapters() -> list[str]:
    return sorted(_REGISTRY)
