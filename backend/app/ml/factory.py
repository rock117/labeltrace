"""按 provider id 解析 Train/Infer Provider（历史名 executor）。"""

from __future__ import annotations

from typing import Any, Callable

from app.core.config import get_settings
from app.core.errors import ValidationAppError
from app.core.logging import get_logger
from app.ml.base import InferProvider, TrainProvider
from app.ml.mock_infer import MockInferProvider
from app.ml.mock_train import MockTrainProvider
from app.ml.stubs import (
    HttpJsonInferProvider,
    HttpJsonTrainProvider,
    LocalInferProvider,
    LocalTrainProvider,
)

logger = get_logger("labeltrace.ml.provider")

_FORBIDDEN_IDS = frozenset({"http", "external"})

TrainFactory = Callable[[], TrainProvider]
InferFactory = Callable[[], InferProvider]

_TRAIN_REGISTRY: dict[str, TrainFactory] = {
    "mock": MockTrainProvider,
    "local": LocalTrainProvider,
}
_INFER_REGISTRY: dict[str, InferFactory] = {
    "mock": MockInferProvider,
    "local": LocalInferProvider,
}


def register_train_provider(provider_id: str, factory: TrainFactory) -> None:
    pid = (provider_id or "").strip()
    if not pid or pid in _FORBIDDEN_IDS:
        raise ValueError(f"非法 train provider id: {provider_id!r}")
    _TRAIN_REGISTRY[pid] = factory


def register_infer_provider(provider_id: str, factory: InferFactory) -> None:
    pid = (provider_id or "").strip()
    if not pid or pid in _FORBIDDEN_IDS:
        raise ValueError(f"非法 infer provider id: {provider_id!r}")
    _INFER_REGISTRY[pid] = factory


def _reject_forbidden(pid: str) -> None:
    if pid in _FORBIDDEN_IDS:
        raise ValidationAppError(
            f"不支持的 Provider id「{pid}」。"
            "请使用具名集成（如 acme_train）并在 config.provider_options 中设 "
            "driver=http_json 与 base_url；本机用 local，联调用 mock。"
        )


def normalize_provider_id(raw: str | None, *, default: str) -> str:
    v = (raw or default or "mock").strip().lower()
    if not v:
        v = "mock"
    _reject_forbidden(v)
    return v


# 历史名
def normalize_executor(raw: str | None, *, default: str) -> str:
    return normalize_provider_id(raw, default=default)


def default_train_provider() -> str:
    return normalize_provider_id(get_settings().train_executor, default="mock")


def default_infer_provider() -> str:
    return normalize_provider_id(get_settings().infer_executor, default="mock")


def default_train_executor() -> str:
    return default_train_provider()


def default_infer_executor() -> str:
    return default_infer_provider()


def _provider_options(config: dict[str, Any] | None) -> dict[str, Any]:
    if not config:
        return {}
    raw = config.get("provider_options") or config.get("providerOptions") or {}
    return dict(raw) if isinstance(raw, dict) else {}


def get_train_provider(
    provider_id: str,
    *,
    config: dict[str, Any] | None = None,
) -> TrainProvider:
    pid = normalize_provider_id(provider_id, default="mock")
    opts = _provider_options(config)
    driver = str(opts.get("driver") or "").strip().lower()
    factory = _TRAIN_REGISTRY.get(pid)
    if factory is not None:
        return factory()
    if driver == "http_json" or opts.get("base_url") or opts.get("baseUrl"):
        logger.info("ml_train_provider_http_json_stub provider_id=%s", pid)
        return HttpJsonTrainProvider(pid)
    logger.error("ml_train_provider_unknown provider_id=%s", pid)
    raise ValidationAppError(
        f"未知训练 Provider「{pid}」。"
        "已注册: mock、local（占位）；或配置 provider_options.driver=http_json"
    )


def get_infer_provider(
    provider_id: str,
    *,
    config: dict[str, Any] | None = None,
) -> InferProvider:
    pid = normalize_provider_id(provider_id, default="mock")
    opts = _provider_options(config)
    driver = str(opts.get("driver") or "").strip().lower()
    factory = _INFER_REGISTRY.get(pid)
    if factory is not None:
        return factory()
    if driver == "http_json" or opts.get("base_url") or opts.get("baseUrl"):
        logger.info("ml_infer_provider_http_json_stub provider_id=%s", pid)
        return HttpJsonInferProvider(pid)
    logger.error("ml_infer_provider_unknown provider_id=%s", pid)
    raise ValidationAppError(
        f"未知推测 Provider「{pid}」。"
        "已注册: mock、local（占位）；或配置 provider_options.driver=http_json"
    )


def get_train_executor(executor_id: str) -> TrainProvider:
    return get_train_provider(executor_id)


def get_infer_executor(executor_id: str) -> InferProvider:
    return get_infer_provider(executor_id)
