"""权重路径解析与下载缓存。"""

from __future__ import annotations

import urllib.error
import urllib.request
from pathlib import Path

from app.core.errors import ValidationAppError
from app.core.logging import get_logger
from app.services.assist_settings import effective_assist_config

logger = get_logger("labeltrace.assist.weights")


def weights_dir() -> Path:
    cfg = effective_assist_config()
    root = Path(cfg["assist_weights_dir"]).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def resolve_weight(filename: str, url: str | None = None) -> Path:
    """本地优先；缺失且提供 url 则下载到缓存目录。"""
    path = weights_dir() / filename
    if path.is_file() and path.stat().st_size > 0:
        return path
    # 也允许把完整路径写在 filename
    alt = Path(filename)
    if alt.is_file() and alt.stat().st_size > 0:
        return alt.resolve()
    if not url:
        logger.error("assist_weight_missing file=%s", filename)
        raise ValidationAppError(
            f"AI 辅助权重不存在：{path}。请放入 ASSIST_WEIGHTS_DIR 或配置下载 URL。"
        )
    logger.info("assist_weight_download file=%s url=%s", filename, url)
    try:
        tmp = path.with_suffix(path.suffix + ".part")
        urllib.request.urlretrieve(url, tmp)  # noqa: S310 — 配置的官方 release URL
        tmp.replace(path)
    except (urllib.error.URLError, OSError) as e:
        logger.exception("assist_weight_download_failed file=%s", filename)
        raise ValidationAppError(f"下载 AI 辅助权重失败：{filename}（{e}）") from e
    if not path.is_file() or path.stat().st_size <= 0:
        raise ValidationAppError(f"AI 辅助权重无效：{path}")
    return path


def detect_weight_path() -> Path:
    """解析检测权重：显式路径优先；否则权重目录内 `.pt` / `.onnx`；最后按 URL 下 ONNX。"""
    cfg = effective_assist_config()
    override = (cfg.get("assist_detect_weight_path") or "").strip()
    if override:
        p = Path(override).expanduser()
        if p.is_file() and p.stat().st_size > 0:
            return p.resolve()
        logger.error("assist_detect_weight_path_missing path=%s", override)
        raise ValidationAppError(f"AI 辅助检测权重不存在：{override}")
    root = weights_dir()
    mid = cfg["assist_detect_model_id"]
    for ext in (".pt", ".pth", ".onnx"):
        candidate = root / f"{mid}{ext}"
        if candidate.is_file() and candidate.stat().st_size > 0:
            return candidate.resolve()
    name = f"{mid}.onnx"
    return resolve_weight(name, cfg.get("assist_detect_model_url") or None)


def sam_encoder_path() -> Path:
    cfg = effective_assist_config()
    return resolve_weight(
        f"{cfg['assist_sam_model_id']}.encoder.onnx",
        cfg.get("assist_sam_encoder_url") or None,
    )


def sam_decoder_path() -> Path:
    cfg = effective_assist_config()
    return resolve_weight(
        f"{cfg['assist_sam_model_id']}.decoder.onnx",
        cfg.get("assist_sam_decoder_url") or None,
    )
