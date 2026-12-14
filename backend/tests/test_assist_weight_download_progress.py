"""权重流式下载与字节进度。"""

from __future__ import annotations

from http.server import BaseHTTPRequestHandler, HTTPServer
from pathlib import Path
from threading import Thread

import pytest

from app.assist.weights import (
    download_url_to_file,
    format_bytes,
    format_speed,
    probe_content_length,
)


def test_format_bytes() -> None:
    assert format_bytes(None) == "?"
    assert format_bytes(500) == "500 B"
    assert "KB" in format_bytes(2048)
    assert "MB" in format_bytes(2 * 1024 * 1024)


def test_format_speed() -> None:
    assert format_speed(None) == "?"
    assert format_speed(100) == "100 B/s"
    assert "KB/s" in format_speed(5 * 1024)
    assert "MB/s" in format_speed(2.5 * 1024 * 1024)


@pytest.fixture()
def http_payload_server():
    body = b"x" * (300 * 1024)

    class Handler(BaseHTTPRequestHandler):
        def do_HEAD(self) -> None:  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()

        def do_GET(self) -> None:  # noqa: N802
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, format: str, *args) -> None:  # noqa: A003
            del format, args

    server = HTTPServer(("127.0.0.1", 0), Handler)
    thread = Thread(target=server.serve_forever, daemon=True)
    thread.start()
    port = server.server_address[1]
    url = f"http://127.0.0.1:{port}/weight.bin"
    try:
        yield url, len(body)
    finally:
        server.shutdown()


def test_probe_and_download_with_progress(http_payload_server, tmp_path: Path) -> None:
    url, size = http_payload_server
    assert probe_content_length(url) == size

    ticks: list[tuple[int, int | None]] = []
    dest = tmp_path / "weight.bin"
    n = download_url_to_file(url, dest, on_progress=lambda a, b: ticks.append((a, b)))
    assert n == size
    assert dest.is_file() and dest.stat().st_size == size
    assert ticks
    assert ticks[-1][0] == size
    assert ticks[-1][1] == size
    assert any(t[0] > 0 for t in ticks)
