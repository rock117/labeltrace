"""BlobStore 抽象：领域层只依赖本接口，不依赖本地路径或云 SDK。"""

from __future__ import annotations

import tempfile
from abc import ABC, abstractmethod
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from typing import BinaryIO, Union

from app.core.logging import get_logger

BlobBody = Union[bytes, BinaryIO]

_logger = get_logger("labeltrace.blobstore")


class BlobStore(ABC):
    """二进制对象存储抽象。

    领域 / API 禁止对具体后端做 isinstance；能力探测走本类方法。
    """

    backend_id: str

    @abstractmethod
    def put(self, key: str, body: BlobBody, content_type: str | None = None) -> None:
        """写入对象。key 为逻辑路径，禁止含用户中文展示路径。"""

    @abstractmethod
    def get(self, key: str) -> Iterator[bytes]:
        """按 key 读取，返回可迭代的字节块。"""

    @abstractmethod
    def delete(self, key: str) -> None:
        """删除对象；不存在时幂等成功。"""

    @abstractmethod
    def exists(self, key: str) -> bool:
        """判断对象是否存在。"""

    # --- 可选能力（默认不支持；具体后端覆盖）---

    def supports_hardlink(self) -> bool:
        """是否支持把本地文件硬链接为对象（同文件系统、不占双倍空间）。"""
        return False

    def hardlink_from(self, key: str, source_path: str) -> None:
        """将本地文件硬链接为对象。不支持时抛 NotImplementedError。"""
        raise NotImplementedError(
            f"存储后端 {self.backend_id!r} 不支持硬链接入库"
        )

    def same_filesystem(self, path: str | Path) -> bool:
        """path 是否与本后端存储根同文件系统（硬链接前置条件）。"""
        return False

    def try_local_path(self, key: str) -> Path | None:
        """若对象已是可直接打开的本地文件（如 FileResponse / Range），返回路径；否则 None。"""
        return None

    @contextmanager
    def local_file(self, key: str, *, suffix: str = "") -> Iterator[Path]:
        """为需要真实路径的工具（ffmpeg 等）提供本地文件。

        - 已有本地路径：直接 yield，不拷贝。
        - 否则：下载到临时文件，退出时删除。
        """
        existing = self.try_local_path(key)
        if existing is not None:
            yield existing
            return
        if not self.exists(key):
            raise FileNotFoundError(key)
        tmp: Path | None = None
        try:
            with tempfile.NamedTemporaryFile(delete=False, suffix=suffix) as f:
                tmp = Path(f.name)
                for chunk in self.get(key):
                    f.write(chunk)
            yield tmp
        finally:
            if tmp is not None:
                try:
                    tmp.unlink(missing_ok=True)
                except OSError:
                    # 临时文件清理失败不影响调用方；记 warning 便于排查磁盘占用
                    _logger.warning("blob_local_file_cleanup_failed path=%s", tmp)
