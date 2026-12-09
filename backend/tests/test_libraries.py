"""素材库树：嵌套创建、同级重名 409、递归删除。"""

from pathlib import Path

from fastapi.testclient import TestClient

from app.main import app
from app.storage.local import LocalFsBlobStore


def _h(user: str) -> dict[str, str]:
    return {"X-User-Id": user}


def test_nested_library_and_sibling_conflict() -> None:
    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "库测试"}, headers=_h("u1")
        )
        assert proj.status_code == 201
        pid = proj.json()["id"]

        root = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "缺陷样本"},
            headers=_h("u1"),
        )
        assert root.status_code == 201
        root_body = root.json()
        assert root_body["path"] == "缺陷样本"
        assert root_body["created_by"]
        assert root_body["created_at"]
        assert root_body["child_count"] == 0
        root_id = root_body["id"]

        child = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "划痕", "parent_id": root_id},
            headers=_h("u1"),
        )
        assert child.status_code == 201
        assert child.json()["path"] == "缺陷样本/划痕"

        tops = client.get(
            f"/api/v1/projects/{pid}/libraries",
            headers=_h("u1"),
        )
        assert tops.status_code == 200
        top_row = next(f for f in tops.json() if f["id"] == root_id)
        assert top_row["child_count"] == 1
        assert top_row["image_count"] == 0

        listed = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={"parent_id": root_id},
            headers=_h("u1"),
        )
        assert listed.status_code == 200
        assert [f["name"] for f in listed.json()] == ["划痕"]

        dup = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "划痕", "parent_id": root_id},
            headers=_h("u1"),
        )
        assert dup.status_code == 409
        assert dup.json()["code"] == "conflict"


def test_child_library_list_includes_direct_media_counts() -> None:
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
        b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "素材库计数"}, headers=_h("cnt1")
        )
        pid = proj.json()["id"]
        root = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "A"},
            headers=_h("cnt1"),
        )
        root_id = root.json()["id"]
        child = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "B", "parent_id": root_id},
            headers=_h("cnt1"),
        )
        child_id = child.json()["id"]
        up = client.post(
            f"/api/v1/libraries/{child_id}/assets",
            headers=_h("cnt1"),
            files={"file": ("a.png", png, "image/png")},
        )
        assert up.status_code == 201, up.text

        listed = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={"parent_id": root_id},
            headers=_h("cnt1"),
        )
        assert listed.status_code == 200
        body = listed.json()
        assert len(body) == 1
        assert body[0]["name"] == "B"
        assert body[0]["image_count"] == 1
        assert body[0]["video_count"] == 0
        assert body[0]["child_count"] == 0


def test_delete_empty_library() -> None:
    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "删空素材库"}, headers=_h("del0")
        )
        pid = proj.json()["id"]
        root = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "空"},
            headers=_h("del0"),
        )
        fid = root.json()["id"]
        deleted = client.delete(f"/api/v1/libraries/{fid}", headers=_h("del0"))
        assert deleted.status_code == 200, deleted.text
        assert deleted.json()["deleted_libraries"] == 1
        assert deleted.json()["deleted_assets"] == 0
        listed = client.get(
            f"/api/v1/projects/{pid}/libraries", headers=_h("del0")
        )
        assert listed.json() == []


def test_delete_library_subtree_and_assets(tmp_path: Path, monkeypatch) -> None:
    from app.core.config import get_settings
    from app.storage.factory import clear_blob_store_cache

    monkeypatch.setenv("BLOB_LOCAL_ROOT", str(tmp_path / "blobs"))
    get_settings.cache_clear()
    clear_blob_store_cache()
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
        b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "删子树"}, headers=_h("del1")
        )
        pid = proj.json()["id"]
        root = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "根"},
            headers=_h("del1"),
        ).json()
        child = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "子", "parent_id": root["id"]},
            headers=_h("del1"),
        ).json()
        up = client.post(
            f"/api/v1/libraries/{child['id']}/assets",
            headers=_h("del1"),
            files={"file": ("a.png", png, "image/png")},
        )
        assert up.status_code == 201, up.text
        key = up.json()["storage_key"]

        deleted = client.delete(
            f"/api/v1/libraries/{root['id']}", headers=_h("del1")
        )
        assert deleted.status_code == 200, deleted.text
        body = deleted.json()
        assert body["deleted_libraries"] == 2
        assert body["deleted_assets"] == 1
        assert (
            client.get(
                f"/api/v1/projects/{pid}/libraries", headers=_h("del1")
            ).json()
            == []
        )
        store = LocalFsBlobStore(tmp_path / "blobs")
        assert store.exists(key)
    get_settings.cache_clear()
    clear_blob_store_cache()


def test_delete_library_rejects_when_asset_referenced(monkeypatch) -> None:
    png = (
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
        b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "删拒"}, headers=_h("del2")
        )
        pid = proj.json()["id"]
        library = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "有引用"},
            headers=_h("del2"),
        ).json()
        up = client.post(
            f"/api/v1/libraries/{library['id']}/assets",
            headers=_h("del2"),
            files={"file": ("a.png", png, "image/png")},
        )
        assert up.status_code == 201
        monkeypatch.setattr(
            "app.services.libraries.asset_has_references",
            lambda db, asset_id: True,
        )
        blocked = client.delete(
            f"/api/v1/libraries/{library['id']}", headers=_h("del2")
        )
        assert blocked.status_code == 409
        still = client.get(
            f"/api/v1/libraries/{library['id']}", headers=_h("del2")
        )
        assert still.status_code == 200


def test_delete_library_hardlink_keeps_source(tmp_path: Path, monkeypatch) -> None:
    from uuid import UUID, uuid4

    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.models.asset import Asset
    from app.services.assets import sha256_file
    from app.storage.factory import clear_blob_store_cache

    blob_root = tmp_path / "blobs"
    src = tmp_path / "src" / "pic.png"
    src.parent.mkdir(parents=True)
    src.write_bytes(
        b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
        b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
        b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
        b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
    )
    monkeypatch.setenv("BLOB_LOCAL_ROOT", str(blob_root))
    get_settings.cache_clear()
    clear_blob_store_cache()
    store = LocalFsBlobStore(blob_root)

    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "硬链删素材库"}, headers=_h("del3")
        )
        pid = proj.json()["id"]
        library = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "链"},
            headers=_h("del3"),
        ).json()
        digest = sha256_file(str(src))
        key = f"proj/{pid}/assets/{digest}.png"
        store.hardlink_from(key, str(src))
        db = SessionLocal()
        try:
            from app.models.library_asset import LibraryAsset

            asset = Asset(
                id=uuid4(),
                project_id=UUID(pid),
                media_kind="image",
                library_id=UUID(library["id"]),
                library_visible=True,
                origin="ingest",
                content_hash=digest,
                storage_backend="local",
                storage_key=key,
                filename="pic.png",
                source_abspath=str(src.resolve()),
                mime="image/png",
            )
            db.add(asset)
            db.flush()
            db.add(
                LibraryAsset(
                    library_id=UUID(library["id"]),
                    asset_id=asset.id,
                )
            )
            db.commit()
        finally:
            db.close()

        deleted = client.delete(
            f"/api/v1/libraries/{library['id']}", headers=_h("del3")
        )
        assert deleted.status_code == 200, deleted.text
        assert src.is_file()
        assert src.read_bytes().startswith(b"\x89PNG")
        assert store.exists(key)
    get_settings.cache_clear()
    clear_blob_store_cache()


def test_flat_libraries_paginated_search_sort() -> None:
    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "打平分页"}, headers=_h("flat1")
        )
        pid = proj.json()["id"]
        root = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "根库"},
            headers=_h("flat1"),
        )
        assert root.status_code == 201
        root_id = root.json()["id"]
        child = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "划痕样本", "parent_id": root_id},
            headers=_h("flat1"),
        )
        assert child.status_code == 201
        other = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "其它"},
            headers=_h("flat1"),
        )
        assert other.status_code == 201

        page = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={"flat": "true", "limit": 2, "offset": 0},
            headers=_h("flat1"),
        )
        assert page.status_code == 200
        body = page.json()
        assert body["total"] == 3
        assert body["limit"] == 2
        assert body["offset"] == 0
        assert len(body["items"]) == 2

        page2 = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={"flat": "true", "limit": 2, "offset": 2},
            headers=_h("flat1"),
        )
        assert page2.status_code == 200
        assert page2.json()["total"] == 3
        assert len(page2.json()["items"]) == 1

        filtered = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={"flat": "true", "q": "划痕", "limit": 60, "offset": 0},
            headers=_h("flat1"),
        )
        assert filtered.status_code == 200
        fbody = filtered.json()
        assert fbody["total"] == 1
        assert fbody["items"][0]["name"] == "划痕样本"
        assert "划痕样本" in fbody["items"][0]["path"]

        asc = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={
                "flat": "true",
                "sort": "created_at_asc",
                "limit": 60,
                "offset": 0,
            },
            headers=_h("flat1"),
        )
        assert asc.status_code == 200
        names_asc = [x["name"] for x in asc.json()["items"]]
        desc = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={
                "flat": "true",
                "sort": "created_at_desc",
                "limit": 60,
                "offset": 0,
            },
            headers=_h("flat1"),
        )
        assert desc.status_code == 200
        names_desc = [x["name"] for x in desc.json()["items"]]
        assert names_asc == list(reversed(names_desc))

        scoped = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={
                "flat": "true",
                "parent_id": root_id,
                "limit": 60,
                "offset": 0,
            },
            headers=_h("flat1"),
        )
        assert scoped.status_code == 200
        sbody = scoped.json()
        assert sbody["total"] == 1
        assert sbody["items"][0]["name"] == "划痕样本"
        assert sbody["items"][0]["id"] != root_id

        by_path = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={
                "flat": "true",
                "sort": "path_asc",
                "limit": 60,
                "offset": 0,
            },
            headers=_h("flat1"),
        )
        assert by_path.status_code == 200
        paths = [x["path"] for x in by_path.json()["items"]]
        assert paths == sorted(paths)

        by_name = client.get(
            f"/api/v1/projects/{pid}/libraries",
            params={
                "flat": "true",
                "sort": "name_desc",
                "limit": 60,
                "offset": 0,
            },
            headers=_h("flat1"),
        )
        assert by_name.status_code == 200
        names = [x["name"] for x in by_name.json()["items"]]
        assert names == sorted(names, reverse=True)
