"""权重路径解析与下载缓存。"""

from __future__ import annotations

import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path

from app.core.errors import ValidationAppError
from app.core.logging import get_logger
from app.services.assist_settings import effective_assist_config

logger = get_logger("labeltrace.assist.weights")

# 下载进度回调：(已下载字节, 本文件总字节|None)
DownloadProgressCb = Callable[[int, int | None], None]

_CHUNK = 256 * 1024
_USER_AGENT = "LabelTrace-assist-weight/1.0"


def weights_dir() -> Path:
    cfg = effective_assist_config()
    root = Path(cfg["assist_weights_dir"]).expanduser().resolve()
    root.mkdir(parents=True, exist_ok=True)
    return root


def probe_content_length(url: str, *, timeout: float = 30.0) -> int | None:
    """HEAD（失败则 Range GET）探测 Content-Length；未知返回 None。不下载正文。"""
    if not url or not (url.startswith("http://") or url.startswith("https://")):
        return None
    headers = {"User-Agent": _USER_AGENT}
    try:
        req = urllib.request.Request(url, method="HEAD", headers=headers)
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            cl = resp.headers.get("Content-Length")
            if cl is not None and str(cl).isdigit():
                n = int(cl)
                return n if n >= 0 else None
    except Exception:
        logger.debug("assist_weight_head_failed url=%s", url, exc_info=True)
    try:
        req = urllib.request.Request(
            url, method="GET", headers={**headers, "Range": "bytes=0-0"}
        )
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            cr = resp.headers.get("Content-Range") or ""
            # bytes 0-0/12345
            if "/" in cr:
                total_s = cr.rsplit("/", 1)[-1].strip()
                if total_s.isdigit():
                    return int(total_s)
            cl = resp.headers.get("Content-Length")
            if cl is not None and str(cl).isdigit():
                # Range 时可能是 1；不可靠，忽略
                pass
    except Exception:
        logger.debug("assist_weight_range_probe_failed url=%s", url, exc_info=True)
    return None


def download_url_to_file(
    url: str,
    dest: Path,
    *,
    on_progress: DownloadProgressCb | None = None,
    timeout: float = 600.0,
) -> int:
    """流式下载到 dest（经 .part）；返回最终字节数。

    on_progress 在分块写入时调用；未知总长时 total 为 None。
    """
    dest.parent.mkdir(parents=True, exist_ok=True)
    tmp = dest.with_suffix(dest.suffix + ".part")
    headers = {"User-Agent": _USER_AGENT}
    req = urllib.request.Request(url, headers=headers)

    def _cleanup_part() -> None:
        try:
            if tmp.is_file():
                tmp.unlink()
        except OSError:
            logger.warning("assist_weight_part_cleanup_failed path=%s", tmp)

    try:
        with urllib.request.urlopen(req, timeout=timeout) as resp:  # noqa: S310
            cl = resp.headers.get("Content-Length")
            total: int | None = int(cl) if cl and str(cl).isdigit() else None
            downloaded = 0
            last_cb = 0.0
            with tmp.open("wb") as out:
                while True:
                    chunk = resp.read(_CHUNK)
                    if not chunk:
                        break
                    out.write(chunk)
                    downloaded += len(chunk)
                    if on_progress is not None:
                        now = time.monotonic()
                        # 节流：≥0.4s 或收尾
                        if (
                            now - last_cb >= 0.4
                            or (total is not None and downloaded >= total)
                        ):
                            last_cb = now
                            on_progress(downloaded, total)
            if on_progress is not None:
                on_progress(downloaded, total if total is not None else downloaded)
        if downloaded <= 0:
            _cleanup_part()
            raise ValidationAppError(f"下载为空：{url}")
        tmp.replace(dest)
        return downloaded
    except ValidationAppError:
        raise
    except (urllib.error.URLError, OSError, TimeoutError) as e:
        logger.exception("assist_weight_download_failed url=%s dest=%s", url, dest)
        _cleanup_part()
        raise ValidationAppError(f"下载 AI 辅助权重失败：{dest.name}（{e}）") from e
    except Exception:
        # 含任务取消等：丢掉半截 .part，避免下次误当完成
        _cleanup_part()
        raise


def resolve_weight(
    filename: str,
    url: str | None = None,
    *,
    on_progress: DownloadProgressCb | None = None,
) -> Path:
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
    download_url_to_file(url, path, on_progress=on_progress)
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


def format_bytes(n: int | None) -> str:
    """人类可读字节数。"""
    if n is None:
        return "?"
    if n < 1024:
        return f"{n} B"
    v = float(n)
    for unit in ("KB", "MB", "GB", "TB"):
        v /= 1024.0
        if v < 1024.0 or unit == "TB":
            if unit == "KB":
                return f"{v:.0f} {unit}"
            return f"{v:.1f} {unit}"
    return f"{n} B"


def format_speed(bytes_per_sec: float | None) -> str:
    """人类可读下载速度（B/s）。"""
    if bytes_per_sec is None or bytes_per_sec < 0:
        return "?"
    if bytes_per_sec < 1024:
        return f"{bytes_per_sec:.0f} B/s"
    v = float(bytes_per_sec)
    for unit in ("KB/s", "MB/s", "GB/s"):
        v /= 1024.0
        if v < 1024.0 or unit == "GB/s":
            if unit == "KB/s":
                return f"{v:.0f} {unit}"
            return f"{v:.1f} {unit}"
    return f"{bytes_per_sec:.0f} B/s"
