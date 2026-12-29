"""项目模型挂共用词表：用量、筛选隔离、覆盖写入、训练不继承、解绑恢复。"""

from __future__ import annotations

import time
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.db.soft_delete import INCLUDE_DELETED, mark_deleted
from app.main import app
from app.models.ml_model import MlModel
from app.models.ml_model_tag import MlModelTag
from app.models.system_event import SystemEvent
from app.models.user import User
from tests.page_items import page_items
from tests.test_admin_soft_delete import PNG


def create(client, url, name):
    response = client.post(url, json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


def import_model(client, project: str, filename: str = "w.pt") -> str:
    response = client.post(
        f"{project}/models/import",
        files={"file": (filename, b"weights", "application/octet-stream")},
    )
    assert response.status_code == 201, response.text
    assert response.json()["tags"] == []
    return response.json()["id"]


def wait_train(client, run_id: str) -> dict:
    row = None
    for _ in range(80):
        row = client.get(f"/api/v1/training-runs/{run_id}").json()
        if row["status"] in ("succeeded", "failed"):
            break
        time.sleep(0.15)
    assert row is not None
    return row


def _workspace():
    owner = f"mtags-{uuid4().hex[:8]}"
    with TestClient(app, headers={"X-User-Id": owner}) as client:
        pid = create(client, "/api/v1/projects", "模型词表")
        project = f"/api/v1/projects/{pid}"
        did = create(client, f"{project}/datasets", "检测")
        lid = create(client, f"{project}/libraries", "原图")
        image = client.post(
            f"/api/v1/libraries/{lid}/assets",
            files={"file": ("a.png", PNG, "image/png")},
        )
        assert image.status_code == 201, image.text
        mid = import_model(client, project)
        yield client, project, did, image.json()["id"], mid, owner


def test_admin_lists_ml_model_tags_table():
    owner = f"admin-{uuid4().hex[:8]}"
    with TestClient(app, headers={"X-User-Id": owner}) as client:
        create(client, "/api/v1/projects", "后台表")
        with SessionLocal() as db:
            user = db.scalar(select(User).where(User.username == owner))
            assert user is not None
            user.is_platform_admin = True
            db.commit()
        tables = client.get("/api/v1/admin/tables")
        assert tables.status_code == 200, tables.text
        names = {row["name"] for row in tables.json()}
        assert "ml_model_tags" in names
        rows = client.get(
            "/api/v1/admin/rows",
            params={"table": "ml_model_tags", "limit": 40, "offset": 0},
        )
        assert rows.status_code == 200, rows.text
        body = rows.json()
        assert "items" in body and "total" in body


def test_model_count_and_filter_isolation():
    gen = _workspace()
    client, project, did, aid, mid, _owner = next(gen)
    try:
        tags = f"{project}/tags"
        night = create(client, tags, "夜班")
        assert client.put(
            f"/api/v1/datasets/{did}/tags", json={"tag_ids": [night]}
        ).is_success
        assert client.put(
            f"/api/v1/assets/{aid}/tags", json={"tag_ids": [night]}
        ).is_success
        assert client.put(
            f"/api/v1/models/{mid}/tags", json={"tag_ids": [night]}
        ).is_success
        row = next(t for t in client.get(tags).json() if t["id"] == night)
        assert row["model_count"] == 1
        assert row["dataset_count"] == 1
        assert row["asset_count"] == 1
        extra = import_model(client, project, "other.pt")
        listed = client.get(f"{project}/models", params={"tag_ids": night}).json()
        assert listed["total"] == 1
        assert listed["items"][0]["id"] == mid
        assert {t["id"] for t in listed["items"][0]["tags"]} == {night}
        datasets = client.get(f"{project}/datasets", params={"tag_ids": night}).json()
        assert [d["id"] for d in datasets] == [did]
        assets = client.get(f"{project}/assets", params={"tag_ids": night}).json()
        assert assets["total"] == 1
        assert extra not in {m["id"] for m in page_items(listed)}
    finally:
        gen.close()


def test_replace_permissions_and_invalid_ids():
    gen = _workspace()
    client, project, did, _aid, mid, _owner = next(gen)
    try:
        tags = f"{project}/tags"
        night = create(client, tags, "夜班")
        line = create(client, tags, "产线A")
        links = f"/api/v1/models/{mid}/tags"
        assert client.put(links, json={"tag_ids": [night, line]}).status_code == 200
        assert {t["id"] for t in client.get(links).json()} == {night, line}
        detail = client.get(f"/api/v1/models/{mid}").json()
        assert {t["id"] for t in detail["tags"]} == {night, line}
        assert client.put(links, json={"tag_ids": [line]}).status_code == 200
        assert [t["id"] for t in client.get(links).json()] == [line]
        other = create(client, "/api/v1/projects", "另一个项目")
        foreign = create(client, f"/api/v1/projects/{other}/tags", "夜班")
        deleted = create(client, tags, "已删")
        assert client.delete(f"{tags}/{deleted}").status_code == 204
        for invalid in (foreign, deleted, str(uuid4()), "bad-id"):
            assert (
                400
                <= client.put(links, json={"tag_ids": [invalid, line]}).status_code
                < 500
            )
            assert (
                400
                <= client.get(
                    f"{project}/models", params={"tag_ids": [line, invalid]}
                ).status_code
                < 500
            )
        assert [t["id"] for t in client.get(links).json()] == [line]
        annotator = f"ann-{uuid4().hex[:8]}"
        assert client.post(
            f"{project}/members",
            json={"user_id": annotator, "roles": ["annotator"]},
        ).is_success
        headers = {"X-User-Id": annotator}
        assert client.get(links, headers=headers).json()[0]["id"] == line
        assert client.put(links, headers=headers, json={"tag_ids": []}).status_code == 403
        viewer = f"viewer-{uuid4().hex[:8]}"
        assert client.post(
            f"{project}/members", json={"user_id": viewer, "roles": ["viewer"]}
        ).is_success
        vheaders = {"X-User-Id": viewer}
        assert client.get(links, headers=vheaders).json()[0]["id"] == line
        assert (
            client.put(links, headers=vheaders, json={"tag_ids": []}).status_code
            == 403
        )
        assert client.put(f"/api/v1/datasets/{did}/tags", json={"tag_ids": [night]}).is_success
        filtered = client.get(f"{project}/models", params={"tag_ids": night}).json()
        assert filtered["total"] == 0
        assert filtered["items"] == []
        with SessionLocal() as db:
            events = list(
                db.scalars(
                    select(SystemEvent).where(
                        SystemEvent.action == "model.tags.update",
                        SystemEvent.resource_id == mid,
                    )
                )
            )
            assert events
    finally:
        gen.close()


def test_union_filter_paginates_after_match():
    gen = _workspace()
    client, project, _did, _aid, mid, _owner = next(gen)
    try:
        tags = f"{project}/tags"
        night = create(client, tags, "夜班")
        line = create(client, tags, "产线A")
        second = import_model(client, project, "b.pt")
        third = import_model(client, project, "c.pt")
        assert client.put(
            f"/api/v1/models/{mid}/tags", json={"tag_ids": [night]}
        ).is_success
        assert client.put(
            f"/api/v1/models/{second}/tags", json={"tag_ids": [line]}
        ).is_success
        listed = client.get(
            f"{project}/models",
            params={"tag_ids": [night, line], "limit": 1, "offset": 0},
        ).json()
        assert listed["total"] == 2
        assert listed["limit"] == 1
        assert len(listed["items"]) == 1
        page2 = client.get(
            f"{project}/models",
            params={"tag_ids": [night, line], "limit": 1, "offset": 1},
        ).json()
        assert page2["total"] == 2
        ids = {listed["items"][0]["id"], page2["items"][0]["id"]}
        assert ids == {mid, second}
        assert third not in ids
    finally:
        gen.close()


def test_train_does_not_inherit_dataset_tags():
    gen = _workspace()
    client, project, did, aid, _mid, owner = next(gen)
    try:
        tags = f"{project}/tags"
        night = create(client, tags, "夜班")
        assert client.put(
            f"/api/v1/datasets/{did}/tags", json={"tag_ids": [night]}
        ).is_success
        cid = create(client, f"{project}/classes", "目标")
        assert (
            client.put(
                f"/api/v1/datasets/{did}/classes", json={"classIds": [cid]}
            ).status_code
            == 200
        )
        client.post(f"/api/v1/datasets/{did}/assets", json={"asset_ids": [aid]})
        assert (
            client.put(
                f"/api/v1/datasets/{did}/assets/{aid}/annotation",
                json={
                    "shapes": {
                        "format": "xyxy_abs",
                        "items": [
                            {"type": "rect", "classId": cid, "bbox": [1, 1, 20, 20]}
                        ],
                    },
                    "status": "ready",
                },
            ).status_code
            == 200
        )
        ver = client.post(
            f"/api/v1/datasets/{did}/versions",
            json={"name": "v-tags", "note": "no inherit"},
        )
        assert ver.status_code == 201, ver.text
        train = client.post(
            f"/api/v1/versions/{ver.json()['id']}/training-runs",
            json={"executor": "mock", "epochs": 1},
        )
        assert train.status_code == 201, train.text
        finished = wait_train(client, train.json()["id"])
        assert finished["status"] == "succeeded", finished
        model_id = finished["model_id"]
        assert client.get(f"/api/v1/models/{model_id}/tags").json() == []
        detail = client.get(f"/api/v1/models/{model_id}").json()
        assert detail["tags"] == []
        listed = client.get(f"{project}/models", params={"tag_ids": night}).json()
        assert model_id not in {m["id"] for m in listed["items"]}
        imported = import_model(client, project, "fresh.pt")
        assert client.get(f"/api/v1/models/{imported}/tags").json() == []
        del owner
    finally:
        gen.close()


def test_delete_hidden_restore_does_not_reattach():
    gen = _workspace()
    client, project, did, _aid, mid, owner = next(gen)
    try:
        tags = f"{project}/tags"
        tid = create(client, tags, "夜班")
        assert client.put(
            f"/api/v1/models/{mid}/tags", json={"tag_ids": [tid]}
        ).is_success
        assert client.put(
            f"/api/v1/datasets/{did}/tags", json={"tag_ids": [tid]}
        ).is_success
        hidden = import_model(client, project, "gone.pt")
        assert client.put(
            f"/api/v1/models/{hidden}/tags", json={"tag_ids": [tid]}
        ).is_success
        with SessionLocal() as db:
            mark_deleted(db.get(MlModel, UUID(hidden)), None)
            db.commit()
        row = next(t for t in client.get(tags).json() if t["id"] == tid)
        assert row["model_count"] == 1
        assert client.delete(f"{tags}/{tid}").status_code == 204
        assert all(t["id"] != tid for t in client.get(tags).json())
        assert client.get(f"{project}/models").json()["total"] >= 1
        assert client.get(f"/api/v1/models/{mid}").status_code == 200
        assert client.get(f"/api/v1/models/{mid}").json()["tags"] == []
        assert client.get(f"/api/v1/datasets/{did}").json()["tags"] == []
        with SessionLocal() as db:
            for target in (mid, hidden):
                link = db.get(
                    MlModelTag, (UUID(target), UUID(tid)), execution_options=INCLUDE_DELETED
                )
                assert link is not None and link.is_deleted == 1
            user = db.scalar(select(User).where(User.username == owner))
            assert user is not None
            user.is_platform_admin = True
            db.commit()
        restore = "/api/v1/admin/rows/restore"
        payload = {"table": "tags", "pk": tid}
        assert client.post(restore, json=payload).status_code == 204
        restored = next(t for t in client.get(tags).json() if t["id"] == tid)
        assert restored["model_count"] == restored["dataset_count"] == 0
        assert client.get(f"/api/v1/models/{mid}/tags").json() == []
        assert client.get(f"/api/v1/datasets/{did}/tags").json() == []
    finally:
        gen.close()
