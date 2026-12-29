"""服务端硬链接入库：同盘硬链、增量重跑、进度可查询。"""

import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from app.core.config import get_settings
from app.main import app
from app.storage.factory import clear_blob_store_cache
from tests.page_items import page_items

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
    b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
    b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _h(user: str) -> dict[str, str]:
    return {"X-User-Id": user}


def _configure(tmp_path: Path, monkeypatch) -> Path:
    blobs = tmp_path / "blobs"
    blobs.mkdir()
    monkeypatch.setenv("INGEST_ALLOW_ROOTS", str(tmp_path))
    monkeypatch.setenv("BLOB_LOCAL_ROOT", str(blobs))
    get_settings.cache_clear()
    clear_blob_store_cache()
    return blobs


@pytest.fixture(autouse=True)
def _reset_settings():
    yield
    get_settings.cache_clear()
    clear_blob_store_cache()


def _poll(client: TestClient, ingest_id: str, headers: dict) -> dict:
    deadline = time.time() + 20
    final = {}
    while time.time() < deadline:
        poll = client.get(f"/api/v1/ingests/{ingest_id}", headers=headers)
        assert poll.status_code == 200, poll.text
        final = poll.json()
        if final["status"] in ("succeeded", "failed"):
            return final
        time.sleep(0.1)
    return final


def test_ingest_library_hardlink_and_rerun(tmp_path: Path, monkeypatch) -> None:
    _configure(tmp_path, monkeypatch)
    media = tmp_path / "media" / "产线A"
    media.mkdir(parents=True)
    src = media / "图1.png"
    src.write_bytes(PNG)

    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "硬链入库"}, headers=_h("ing-owner")
        )
        pid = proj.json()["id"]
        started = client.post(
            f"/api/v1/projects/{pid}/ingests",
            json={"media_root": str(tmp_path / "media")},
            headers=_h("ing-owner"),
        )
        assert started.status_code == 202, started.text
        ingest_id = started.json()["id"]
        listed = client.get(
            f"/api/v1/projects/{pid}/ingests", headers=_h("ing-owner")
        )
        assert listed.status_code == 200
        assert any(r["id"] == ingest_id for r in page_items(listed))

        final = _poll(client, ingest_id, _h("ing-owner"))
        assert final["status"] == "succeeded", final
        assert final["stats"]["libraryFiles"] == 1
        assert final["stats"]["linked"] == 1

        libraries = client.get(
            f"/api/v1/projects/{pid}/libraries", headers=_h("ing-owner")
        )
        assert libraries.status_code == 200
        kids = libraries.json()
        library = next(f for f in kids if f["name"] == "产线A")
        assets = client.get(
            f"/api/v1/libraries/{library['id']}/assets", headers=_h("ing-owner")
        )
        assert assets.status_code == 200
        items = assets.json()["items"]
        assert len(items) == 1
        assert items[0]["filename"] == "图1.png"
        assert items[0]["origin"] == "ingest"
        assert items[0]["source_path"] == "产线A/图1.png"
        assert items[0]["source_abspath"] == str(src.resolve())
        assert src.is_file()
        assert src.read_bytes() == PNG

        again = client.post(
            f"/api/v1/projects/{pid}/ingests",
            json={"media_root": str(tmp_path / "media")},
            headers=_h("ing-owner"),
        )
        assert again.status_code == 202, again.text
        final2 = _poll(client, again.json()["id"], _h("ing-owner"))
        assert final2["status"] == "succeeded", final2
        assert final2["stats"]["reused"] >= 1

        extra = media / "图2.png"
        extra.write_bytes(PNG + b"")  # same bytes → reused hash
        extra.write_bytes(
            b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
            b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
            b"\x00\x00\x00\nIDATx\x9cc`\x00\x00\x00\x02\x00\x01"
            b"\xe5'\xde\xfc\x00\x00\x00\x00IEND\xaeB`\x82"
        )
        third = client.post(
            f"/api/v1/projects/{pid}/ingests",
            json={"media_root": str(tmp_path / "media")},
            headers=_h("ing-owner"),
        )
        final3 = _poll(client, third.json()["id"], _h("ing-owner"))
        assert final3["status"] == "succeeded", final3
        assets2 = client.get(
            f"/api/v1/libraries/{library['id']}/assets", headers=_h("ing-owner")
        )
        names = {a["filename"] for a in assets2.json()["items"]}
        assert "图1.png" in names
        assert "图2.png" in names

        aid = next(a["id"] for a in assets2.json()["items"] if a["filename"] == "图1.png")
        gone = client.delete(f"/api/v1/assets/{aid}", headers=_h("ing-owner"))
        assert gone.status_code == 204, gone.text
        assert src.is_file()
        assert src.read_bytes() == PNG
        assert media.is_dir()


def test_ingest_yolo_update_and_forbidden(tmp_path: Path, monkeypatch) -> None:
    _configure(tmp_path, monkeypatch)
    yolo = tmp_path / "yolo"
    (yolo / "train" / "images").mkdir(parents=True)
    (yolo / "train" / "labels").mkdir(parents=True)
    (yolo / "data.yaml").write_text("names: [scratch]\n", encoding="utf-8")
    img = yolo / "train" / "images" / "a.png"
    img.write_bytes(PNG)
    (yolo / "train" / "labels" / "a.txt").write_text("0 0.5 0.5 1 1\n", encoding="utf-8")

    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "YOLO硬链"}, headers=_h("yolo-owner")
        )
        pid = proj.json()["id"]
        client.post(
            f"/api/v1/projects/{pid}/members",
            json={"user_id": "yolo-view", "roles": ["viewer"]},
            headers=_h("yolo-owner"),
        )
        denied = client.post(
            f"/api/v1/projects/{pid}/ingests",
            json={"yolo_root": str(yolo), "dataset_name": "已标"},
            headers=_h("yolo-view"),
        )
        assert denied.status_code == 403

        started = client.post(
            f"/api/v1/projects/{pid}/ingests",
            json={"yolo_root": str(yolo), "dataset_name": "已标", "profile": "detect"},
            headers=_h("yolo-owner"),
        )
        assert started.status_code == 202, started.text
        final = _poll(client, started.json()["id"], _h("yolo-owner"))
        assert final["status"] == "succeeded", final
        ds_id = final["dataset_id"]
        assert ds_id
        mem = client.get(f"/api/v1/datasets/{ds_id}/assets", headers=_h("yolo-owner"))
        assert mem.status_code == 200
        members = page_items(mem)
        assert len(members) == 1
        loaded = client.get(
            f"/api/v1/datasets/{ds_id}/assets/{members[0]['asset_id']}/annotation",
            headers=_h("yolo-owner"),
        ).json()
        loaded_items = (loaded.get("shapes") or {}).get("items") or []
        assert loaded_items
        assert all(it.get("origin") == "import" for it in loaded_items)
        assert loaded.get("annotated_at")

        (yolo / "train" / "labels" / "a.txt").write_text("", encoding="utf-8")
        upd = client.post(
            f"/api/v1/projects/{pid}/ingests",
            json={"yolo_root": str(yolo), "dataset_id": ds_id, "profile": "detect"},
            headers=_h("yolo-owner"),
        )
        final2 = _poll(client, upd.json()["id"], _h("yolo-owner"))
        assert final2["status"] == "succeeded", final2
        assert final2["stats"]["reused"] >= 1


def test_ingest_rejects_outside_allowlist(tmp_path: Path, monkeypatch) -> None:
    _configure(tmp_path, monkeypatch)
    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "越权路径"}, headers=_h("deny-owner")
        )
        pid = proj.json()["id"]
        resp = client.post(
            f"/api/v1/projects/{pid}/ingests",
            json={"media_root": str(Path.cwd())},
            headers=_h("deny-owner"),
        )
        assert resp.status_code == 422
