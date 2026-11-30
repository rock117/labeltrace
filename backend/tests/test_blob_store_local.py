"""LocalFsBlobStore 集成测试。"""

from pathlib import Path

from app.storage.local import LocalFsBlobStore


def test_local_put_get_exists_delete(tmp_path: Path) -> None:
    store = LocalFsBlobStore(tmp_path)
    key = "proj/abc/assets/deadbeef.jpg"
    payload = b"\xff\xd8\xff fake-jpeg"

    assert store.exists(key) is False
    store.put(key, payload, content_type="image/jpeg")
    assert store.exists(key) is True

    data = b"".join(store.get(key))
    assert data == payload

    store.delete(key)
    assert store.exists(key) is False
    store.delete(key)  # 幂等


def test_local_hardlink_delete_does_not_remove_source(tmp_path: Path) -> None:
    store = LocalFsBlobStore(tmp_path / "blobs")
    src = tmp_path / "media" / "a.bin"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"hello-hardlink")
    store.hardlink_from("proj/x/assets/abcd.bin", str(src))
    assert store.exists("proj/x/assets/abcd.bin")
    store.delete("proj/x/assets/abcd.bin")
    assert src.is_file()
    assert src.read_bytes() == b"hello-hardlink"


def test_local_put_over_hardlink_does_not_mutate_source(tmp_path: Path) -> None:
    store = LocalFsBlobStore(tmp_path / "blobs")
    src = tmp_path / "media" / "a.bin"
    src.parent.mkdir(parents=True)
    src.write_bytes(b"original-bytes")
    store.hardlink_from("proj/x/assets/abcd.bin", str(src))
    store.put("proj/x/assets/abcd.bin", b"new-blob-only")
    assert src.read_bytes() == b"original-bytes"
    assert b"".join(store.get("proj/x/assets/abcd.bin")) == b"new-blob-only"


def test_local_rejects_path_traversal(tmp_path: Path) -> None:
    store = LocalFsBlobStore(tmp_path)
    try:
        store.put("../outside.bin", b"x")
        raised = False
    except ValueError:
        raised = True
    assert raised


def test_local_capability_surface(tmp_path: Path) -> None:
    store = LocalFsBlobStore(tmp_path / "blobs")
    assert store.supports_hardlink() is True
    assert store.same_filesystem(tmp_path / "blobs") is True
    key = "proj/x/assets/cap.bin"
    assert store.try_local_path(key) is None
    store.put(key, b"data")
    path = store.try_local_path(key)
    assert path is not None and path.is_file()
    with store.local_file(key, suffix=".bin") as opened:
        assert opened == path
        assert opened.read_bytes() == b"data"


def test_base_local_file_downloads_when_no_native_path(tmp_path: Path) -> None:
    """无 try_local_path 的后端走默认 local_file 下载。"""
    from app.storage.base import BlobStore

    class MemStore(BlobStore):
        backend_id = "mem"

        def __init__(self) -> None:
            self._data: dict[str, bytes] = {}

        def put(self, key, body, content_type=None) -> None:
            self._data[key] = bytes(body)

        def get(self, key):
            yield self._data[key]

        def delete(self, key) -> None:
            self._data.pop(key, None)

        def exists(self, key) -> bool:
            return key in self._data

    store = MemStore()
    store.put("a.bin", b"remote-bytes")
    assert store.supports_hardlink() is False
    assert store.try_local_path("a.bin") is None
    with store.local_file("a.bin", suffix=".bin") as path:
        assert path.is_file()
        assert path.read_bytes() == b"remote-bytes"
    assert not path.exists()
