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
