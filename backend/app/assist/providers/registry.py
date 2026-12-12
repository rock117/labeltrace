"""按 provider id / driver 解析 AssistInferenceProvider。"""

from __future__ import annotations

from typing import Any, Callable

from app.assist.providers.base import AssistInferenceProvider, ProviderContext
from app.assist.providers.http_json import DRIVER_ID as HTTP_JSON_DRIVER
from app.assist.providers.http_json import HttpJsonAssistProvider
from app.assist.providers.local import LocalAssistProvider
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.provider.registry")

ProviderFactory = Callable[[ProviderContext], AssistInferenceProvider]

_REGISTRY: dict[str, ProviderFactory] = {
    "local": LocalAssistProvider,
}


def register_provider(provider_id: str, factory: ProviderFactory) -> None:
    pid = (provider_id or "").strip()
    if not pid:
        raise ValueError("provider_id 不能为空")
    _REGISTRY[pid] = factory


def get_inference_provider(ctx: ProviderContext) -> AssistInferenceProvider:
    pid = (ctx.provider_id or "local").strip() or "local"
    opts = dict(ctx.options or {})
    driver = str(opts.get("driver") or "").strip().lower()

    factory = _REGISTRY.get(pid)
    if factory is not None:
        return factory(ctx)

    # 未单独注册的集成名：若声明 http_json 驱动或带 base_url，走可复用 HTTP 驱动
    if driver == HTTP_JSON_DRIVER or opts.get("base_url") or opts.get("baseUrl"):
        logger.info(
            "assist_provider_http_json_fallback provider_id=%s", pid
        )
        return HttpJsonAssistProvider(ctx)

    logger.error("assist_provider_unknown provider_id=%s", pid)
    raise ValidationAppError(
        f"未知辅助推理 Provider「{pid}」。"
        "请使用 local，或配置 provider_options.driver=http_json 与 base_url，"
        "或注册具名适配器。"
    )


def list_builtin_provider_ids() -> list[str]:
    return sorted(_REGISTRY.keys())
