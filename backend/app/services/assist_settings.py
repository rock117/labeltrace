"""AI 辅助生效配置：system_settings.assist_config（JSON）优先，否则环境变量。"""

from __future__ import annotations

import json
from typing import Any

from sqlalchemy.orm import Session

from app.core.config import get_settings
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist_settings")

# 可入库覆盖的键（与 Settings / 后台配置页一致）
ASSIST_CONFIG_KEYS: tuple[str, ...] = (
    "assist_weights_dir",
    "assist_detect_model_id",
    "assist_detect_weight_path",
    "assist_sam_model_id",
    "assist_ort_device",
    "assist_detect_model_url",
    "assist_sam_encoder_url",
    "assist_sam_decoder_url",
)


def env_assist_config() -> dict[str, str]:
    s = get_settings()
    return {
        "assist_weights_dir": s.assist_weights_dir or "",
        "assist_detect_model_id": s.assist_detect_model_id or "",
        "assist_detect_weight_path": s.assist_detect_weight_path or "",
        "assist_sam_model_id": s.assist_sam_model_id or "",
        "assist_ort_device": (s.assist_ort_device or "cpu").lower(),
        "assist_detect_model_url": s.assist_detect_model_url or "",
        "assist_sam_encoder_url": s.assist_sam_encoder_url or "",
        "assist_sam_decoder_url": s.assist_sam_decoder_url or "",
    }


def _parse_overrides(raw: str | None) -> dict[str, str] | None:
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError as e:
        logger.warning("assist_config_json_invalid err=%s", e)
        return None
    if not isinstance(data, dict):
        logger.warning("assist_config_not_object")
        return None
    out: dict[str, str] = {}
    for k in ASSIST_CONFIG_KEYS:
        if k not in data:
            continue
        v = data[k]
        if v is None:
            continue
        out[k] = str(v)
    return out


def load_assist_overrides(db: Session | None) -> dict[str, str] | None:
    """库内覆盖；None 表示未配置（应用环境变量）。"""
    if db is None:
        from app.db.session import SessionLocal

        session = SessionLocal()
        try:
            return load_assist_overrides(session)
        finally:
            session.close()
    from app.models.system_setting import SystemSetting

    row = db.get(SystemSetting, 1)
    if row is None:
        return None
    return _parse_overrides(row.assist_config)


def effective_assist_config(db: Session | None = None) -> dict[str, str]:
    """生效配置字典。"""
    base = env_assist_config()
    overrides = load_assist_overrides(db)
    if not overrides:
        return base
    merged = dict(base)
    merged.update(overrides)
    if merged.get("assist_ort_device"):
        merged["assist_ort_device"] = merged["assist_ort_device"].lower()
    return merged


def assist_field_sources(db: Session | None = None) -> dict[str, str]:
    """每个键的来源：database | environment。"""
    overrides = load_assist_overrides(db) or {}
    return {
        k: ("database" if k in overrides else "environment")
        for k in ASSIST_CONFIG_KEYS
    }


def normalize_assist_override_value(key: str, value: Any) -> str:
    from app.core.errors import ValidationAppError

    if key not in ASSIST_CONFIG_KEYS:
        raise ValidationAppError(f"未知配置项：{key}")
    text = "" if value is None else str(value).strip()
    if key == "assist_ort_device":
        text = text.lower()
        if text not in ("cpu", "cuda"):
            raise ValidationAppError("推理设备仅支持 cpu 或 cuda")
    return text


def dump_assist_overrides(values: dict[str, Any]) -> str:
    """序列化待写入库的覆盖（只保留已知键）。"""
    out: dict[str, str] = {}
    for k in ASSIST_CONFIG_KEYS:
        if k not in values:
            continue
        out[k] = normalize_assist_override_value(k, values[k])
    return json.dumps(out, ensure_ascii=False)
