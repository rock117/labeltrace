"""本地文件系统 BlobStore：根目录 + 逻辑 key。"""

import os
from collections.abc import Iterator
from pathlib import Path

from app.core.logging import get_logger
from app.storage.base import BlobBody, BlobStore

logger = get_logger("labeltrace.blobstore.local")


class LocalFsBlobStore(BlobStore):
    backend_id = "local"

    def __init__(self, root: str | Path) -> None:
        self._root = Path(root).resolve()
        self._root.mkdir(parents=True, exist_ok=True)

    def _path_for(self, key: str) -> Path:
        # 禁止路径穿越：规范化后必须仍在 root 下
        safe = key.replace("\\", "/").lstrip("/")
        if ".." in safe.split("/"):
            raise ValueError(f"非法 storage key: {key}")
        path = (self._root / safe).resolve()
        if not str(path).startswith(str(self._root)):
            raise ValueError(f"非法 storage key: {key}")
        return path

    def supports_hardlink(self) -> bool:
        return True

    def same_filesystem(self, path: str | Path) -> bool:
        other = Path(path).resolve()
        try:
            return other.stat().st_dev == self._root.stat().st_dev
        except OSError as e:
            # 无法 stat 时视为不同 FS（硬链接不可用）；记日志便于排查权限/路径
            logger.warning(
                "same_filesystem_stat_failed path=%s root=%s err=%s",
                other,
                self._root,
                e,
            )
            return False

    def try_local_path(self, key: str) -> Path | None:
        path = self._path_for(key)
        return path if path.is_file() else None

    def _unlink_blob_only(self, path: Path) -> None:
        """只摘掉 Blob 根下的目录项。硬链接时不得改写/删除源文件 inode。"""
        resolved = path.resolve()
        try:
            resolved.relative_to(self._root)
        except ValueError as e:
            raise ValueError(f"拒绝删除 Blob 根之外的路径: {resolved}") from e
        if resolved == self._root or resolved.is_dir():
            raise ValueError(f"拒绝删除目录: {resolved}")
        if resolved.is_file():
            resolved.unlink()

    def put(self, key: str, body: BlobBody, content_type: str | None = None) -> None:
        path = self._path_for(key)
        path.parent.mkdir(parents=True, exist_ok=True)
        # 若 dest 是指向源文件的硬链接，直接 write 会改源内容；先摘链再写新文件
        if path.exists():
            self._unlink_blob_only(path)
        if isinstance(body, (bytes, bytearray)):
            path.write_bytes(body)
        else:
            with path.open("wb") as f:
                while True:
                    chunk = body.read(1024 * 1024)
                    if not chunk:
                        break
                    f.write(chunk)

    def get(self, key: str) -> Iterator[bytes]:
        path = self._path_for(key)
        with path.open("rb") as f:
            while True:
                chunk = f.read(1024 * 1024)
                if not chunk:
                    break
                yield chunk

    def delete(self, key: str) -> None:
        self._unlink_blob_only(self._path_for(key))

    def exists(self, key: str) -> bool:
        return self._path_for(key).is_file()

    def hardlink_from(self, key: str, source_path: str) -> None:
        src = Path(source_path).resolve()
        if not src.is_file():
            raise FileNotFoundError(source_path)
        dest = self._path_for(key)
        if dest == src:
            raise ValueError("拒绝把源文件当作 Blob 目标（会改到源目录）")
        dest.parent.mkdir(parents=True, exist_ok=True)
        if dest.is_file():
            return
        try:
            os.link(src, dest)
        except OSError as e:
            winerr = getattr(e, "winerror", None)
            if e.errno == 18 or winerr == 17:
                raise OSError(
                    e.errno,
                    "源目录与 Blob 存储不在同一文件系统，无法硬链接",
                    str(src),
                ) from e
            raise
