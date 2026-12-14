"""外部 Assist Runner：从 provider_options 拼启动命令（路径来自后台配置）。"""

from __future__ import annotations

from pathlib import Path
from typing import Any


KNOWN_ADAPTERS: frozenset[str] = frozenset({"wevisone_vl"})
RUNNER_OPTION_KEYS: frozenset[str] = frozenset(
    {"python_bin", "model_path", "adapter", "device", "dtype", "listen_port"}
)
DEFAULT_LISTEN_PORT = 9101


def normalize_external_options(opts: dict[str, Any] | None) -> dict[str, Any]:
    """规范化字段。外部 Runner 不要求用户填 base_url，推理默认本机 127.0.0.1:listen_port。"""
    if not opts:
        return {}
    out = dict(opts)
    for src, dst in (
        ("pythonBin", "python_bin"),
        ("modelPath", "model_path"),
        ("baseUrl", "base_url"),
        ("apiKeyEnv", "api_key_env"),
        ("remoteModelId", "remote_model_id"),
        ("timeoutS", "timeout_s"),
        ("listenPort", "listen_port"),
    ):
        if src in out and dst not in out:
            out[dst] = out.pop(src)
        elif src in out:
            out.pop(src, None)

    py = str(out.get("python_bin") or "").strip()
    if py:
        out["python_bin"] = py
    else:
        out.pop("python_bin", None)

    mp = str(out.get("model_path") or "").strip()
    if mp:
        out["model_path"] = mp
    else:
        out.pop("model_path", None)

    adapter = str(out.get("adapter") or "").strip().lower()
    if adapter:
        out["adapter"] = adapter
    else:
        out.pop("adapter", None)

    device = str(out.get("device") or "").strip()
    if device:
        out["device"] = device
    dtype = str(out.get("dtype") or "").strip()
    if dtype:
        out["dtype"] = dtype

    port = _parse_listen_port(out.get("listen_port"))
    if port is not None:
        out["listen_port"] = port
    else:
        out.pop("listen_port", None)

    # 外部 Runner：本机 python sidecar → 固定本机回环，勿让用户填「远程地址」
    if out.get("python_bin") and out.get("model_path") and out.get("adapter"):
        listen = int(out.get("listen_port") or DEFAULT_LISTEN_PORT)
        out["listen_port"] = listen
        out["base_url"] = f"http://127.0.0.1:{listen}"
        out["driver"] = out.get("driver") or "http_json"
    else:
        base = str(out.get("base_url") or "").strip().rstrip("/")
        if base:
            out["base_url"] = base
        else:
            out.pop("base_url", None)

    return out


def _parse_listen_port(raw: Any) -> int | None:
    if raw is None or raw == "":
        return None
    try:
        n = int(raw)
    except (TypeError, ValueError):
        return None
    if 1 <= n <= 65535:
        return n
    return None


def is_external_runner_options(opts: dict[str, Any] | None) -> bool:
    """是否具备外部 Runner 三件套（与「纯远程 HTTP」区分）。"""
    o = normalize_external_options(opts)
    return bool(o.get("python_bin") and o.get("model_path") and o.get("adapter"))


def validate_runner_paths(opts: dict[str, Any] | None) -> None:
    """提交前校验本机路径：python_bin / model_path 必须存在，否则拒绝保存。

    Raises:
        ValidationAppError: 路径缺失或不是预期类型。
    """
    from app.core.errors import ValidationAppError

    o = normalize_external_options(opts)
    py = str(o.get("python_bin") or "").strip()
    model = str(o.get("model_path") or "").strip()
    adapter = str(o.get("adapter") or "").strip()
    if not py or not model or not adapter:
        raise ValidationAppError(
            "外部 Runner 须同时配置 python_bin、model_path、adapter"
        )

    py_path = Path(py)
    if not py_path.is_file():
        raise ValidationAppError(
            f"python_bin 不存在或不是文件：{py}"
        )

    model_path = Path(model)
    if not model_path.exists():
        raise ValidationAppError(
            f"model_path 不存在：{model}"
        )
    if not (model_path.is_file() or model_path.is_dir()):
        raise ValidationAppError(
            f"model_path 须为文件或目录：{model}"
        )

    if adapter not in KNOWN_ADAPTERS:
        known = ", ".join(sorted(KNOWN_ADAPTERS)) or "(none)"
        raise ValidationAppError(
            f"未知 adapter「{adapter}」；已知：{known}"
        )

    script = (
        Path(__file__).resolve().parents[3] / "tools" / "assist_ext" / "server.py"
    )
    if not script.is_file():
        raise ValidationAppError(
            f"找不到 assist_ext 入口脚本：{script}"
        )


def resolve_http_catalog_source(opts: dict[str, Any] | None) -> str:
    """provider≠local 时的 source：external_runner 或 remote。"""
    return "external_runner" if is_external_runner_options(opts) else "remote"


def strip_runner_options(opts: dict[str, Any] | None) -> dict[str, Any] | None:
    """去掉 Runner 专用键，留下纯 HTTP 配置。"""
    if not opts:
        return None
    out = normalize_external_options(opts)
    for k in RUNNER_OPTION_KEYS:
        out.pop(k, None)
    return out or None


def build_launch_command(
    opts: dict[str, Any] | None,
    *,
    server_script: str | None = None,
    host: str = "127.0.0.1",
    port: int | None = None,
) -> str | None:
    """返回推荐启动命令；缺 python/model/adapter 时返回 None。"""
    o = normalize_external_options(opts)
    py = o.get("python_bin")
    model = o.get("model_path")
    adapter = o.get("adapter")
    if not py or not model or not adapter:
        return None
    script = server_script or str(
        Path(__file__).resolve().parents[3] / "tools" / "assist_ext" / "server.py"
    )
    device = o.get("device") or "cuda:0"
    dtype = o.get("dtype") or "bfloat16"
    listen_port = port or int(o.get("listen_port") or DEFAULT_LISTEN_PORT)
    parts = [
        str(py),
        str(script),
        "--adapter",
        str(adapter),
        "--model",
        str(model),
        "--device",
        str(device),
        "--dtype",
        str(dtype),
        "--host",
        host,
        "--port",
        str(listen_port),
    ]
    return " ".join(parts)
