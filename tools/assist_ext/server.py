#!/usr/bin/env python3
"""通用外部 Assist HTTP 服务：用「配置的 python」启动，勿在 LabelTrace 主 venv 里 import 重模型。

示例：
  /data/wevisone/venv/bin/python tools/assist_ext/server.py \\
    --adapter wevisone_vl \\
    --model /data/wevisone/models/WeVisOne-VL-4B \\
    --device cuda:0 --port 9101
"""

from __future__ import annotations

import argparse
import base64
import json
import logging
import sys
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import numpy as np

# 允许直接 python server.py 运行
_ROOT = Path(__file__).resolve().parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from adapters import get_factory, list_adapters, load_builtin  # noqa: E402

logger = logging.getLogger("assist_ext")


def _decode_image_bgr(body: dict[str, Any]) -> np.ndarray:
    image = body.get("image") or {}
    b64 = image.get("base64")
    if not b64:
        raise ValueError("image.base64 required")
    raw = base64.b64decode(b64)
    arr = np.frombuffer(raw, dtype=np.uint8)
    try:
        import cv2
    except ImportError as e:
        raise RuntimeError("adapter host needs opencv (cv2) to decode JPEG") from e
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValueError("cannot decode image")
    return img


class AssistExtHandler(BaseHTTPRequestHandler):
    adapter: Any = None

    def log_message(self, fmt: str, *args: Any) -> None:
        logger.info("%s - %s", self.address_string(), fmt % args)

    def _read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        raw = self.rfile.read(length) if length else b"{}"
        data = json.loads(raw.decode("utf-8") or "{}")
        if not isinstance(data, dict):
            raise ValueError("body must be JSON object")
        return data

    def _write_json(self, code: int, payload: dict[str, Any]) -> None:
        data = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        self.send_response(code)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        if path in ("/health", "/v1/health"):
            self._write_json(
                200,
                {
                    "ok": True,
                    "adapters": list_adapters(),
                },
            )
            return
        self._write_json(404, {"detail": "not found"})

    def do_POST(self) -> None:  # noqa: N802
        path = urlparse(self.path).path
        try:
            body = self._read_json()
            if path == "/v1/detect":
                img = _decode_image_bgr(body)
                conf = float(body.get("conf") or 0.25)
                iou = float(body.get("iou") or 0.45)
                prompt = body.get("prompt")
                prompt_s = str(prompt).strip() if prompt is not None else None
                items = self.adapter.detect(
                    img, conf=conf, iou=iou, prompt=prompt_s
                )
                self._write_json(200, {"items": items})
                return
            if path == "/v1/segment-click":
                self._write_json(
                    501, {"detail": "segment-click not implemented for this adapter"}
                )
                return
            self._write_json(404, {"detail": "not found"})
        except Exception as exc:
            logger.exception("assist_ext_request_failed")
            self._write_json(
                500,
                {
                    "detail": str(exc) or type(exc).__name__,
                    "trace": traceback.format_exc()[-2000:],
                },
            )


def main(argv: list[str] | None = None) -> int:
    logging.basicConfig(
        level=logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s %(message)s",
    )
    load_builtin()
    p = argparse.ArgumentParser(description="LabelTrace assist external HTTP runner")
    p.add_argument(
        "--adapter",
        required=True,
        help=f"adapter name; known after load: {', '.join(list_adapters()) or '…'}",
    )
    p.add_argument("--model", required=True, help="model path / weights root")
    p.add_argument("--device", default="cuda:0")
    p.add_argument("--dtype", default="bfloat16")
    p.add_argument("--backend", default="transformers")
    p.add_argument("--task", default="detection", help="adapter-specific task")
    p.add_argument("--host", default="127.0.0.1")
    p.add_argument("--port", type=int, default=9101)
    args = p.parse_args(argv)

    factory = get_factory(args.adapter)
    logger.info(
        "loading adapter=%s model=%s device=%s",
        args.adapter,
        args.model,
        args.device,
    )
    adapter = factory(
        model_path=args.model,
        device=args.device,
        dtype=args.dtype,
        backend=args.backend,
        task=args.task,
    )
    AssistExtHandler.adapter = adapter
    server = ThreadingHTTPServer((args.host, args.port), AssistExtHandler)
    logger.info("assist_ext listening on http://%s:%s", args.host, args.port)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        logger.info("shutting down")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
