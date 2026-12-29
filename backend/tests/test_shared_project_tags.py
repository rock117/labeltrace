"""共用标签的覆盖写入、筛选隔离、解绑和恢复。"""

from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.db.soft_delete import INCLUDE_DELETED, mark_deleted
from app.main import app
from app.models.asset import Asset
from app.models.asset_tag import AssetTag
from app.models.dataset import Dataset
from app.models.dataset_tag import DatasetTag
from app.models.system_event import SystemEvent
from app.models.user import User
from tests.test_admin_soft_delete import PNG


def create(client, url, name):
    response = client.post(url, json={"name": name})
    assert response.status_code == 201, response.text
    return response.json()["id"]


@pytest.fixture
def workspace():
    owner = f"tags-{uuid4().hex[:8]}"
    with TestClient(app, headers={"X-User-Id": owner}) as client:
        pid = create(client, "/api/v1/projects", "共用词表")
        project = f"/api/v1/projects/{pid}"
        did = create(client, f"{project}/datasets", "检测")
        lid = create(client, f"{project}/libraries", "原图")
        image = client.post(
            f"/api/v1/libraries/{lid}/assets",
            files={"file": ("a.png", PNG, "image/png")},
        )
        assert image.status_code == 201, image.text
        yield client, project, did, image.json()["id"]


def test_replace_and_filter(workspace):
    client, project, did, aid = workspace
    tags = f"{project}/tags"
    datasets = f"{project}/datasets"
    dataset = f"/api/v1/datasets/{did}"
    links = f"{dataset}/tags"
    asset = f"/api/v1/assets/{aid}/tags"
    night = create(client, tags, "夜班")
    line = create(client, tags, "产线")
    second = create(client, datasets, "第二集")
    assert client.put(links, json={"tag_ids": [night, line, line]}).status_code == 200
    assert {t["id"] for t in client.get(links).json()} == {night, line}
    assert client.put(links, json={"tag_ids": [night]}).status_code == 200
    assert client.get(dataset).json()["tags"] == [{"id": night, "name": "夜班"}]
    assert client.get(f"{project}/assets", params={"tag_ids": night}).json()["total"] == 0
    assert client.put(asset, json={"tag_ids": [line]}).status_code == 200
    assert client.get(datasets, params={"tag_ids": line}).json() == []
    counts = {t["id"]: (t["dataset_count"], t["asset_count"]) for t in client.get(tags).json()}
    assert counts == {night: (1, 0), line: (0, 1)}
    assert client.put(f"/api/v1/datasets/{second}/tags", json={"tag_ids": [line]}).is_success
    create(client, datasets, "没有挂载")
    rows = client.get(datasets, params={"tag_ids": [night, line]}).json()
    assert {row["id"]: row["tags"][0]["id"] for row in rows} == {did: night, second: line}

    other = create(client, "/api/v1/projects", "另一个项目")
    foreign = create(client, f"/api/v1/projects/{other}/tags", "夜班")
    deleted = create(client, tags, "已删")
    assert client.delete(f"{tags}/{deleted}").status_code == 204
    for invalid in (foreign, deleted, str(uuid4()), "bad-id"):
        for url in (links, asset):
            assert 400 <= client.put(url, json={"tag_ids": [invalid, line]}).status_code < 500
        assert 400 <= client.get(datasets, params={"tag_ids": [night, invalid]}).status_code < 500
    assert [t["id"] for t in client.get(links).json()] == [night]
    assert [t["id"] for t in client.get(asset).json()] == [line]
    viewer = f"viewer-{uuid4().hex[:8]}"
    assert client.post(f"{project}/members", json={"user_id": viewer, "roles": ["viewer"]}).is_success
    headers = {"X-User-Id": viewer}
    assert client.get(links, headers=headers).json()[0]["id"] == night
    assert client.put(links, headers=headers, json={"tag_ids": []}).status_code == 403
    assert client.put(links, json={"tag_ids": []}).json() == []


def test_delete_restore_and_audit(workspace):
    client, project, did, aid = workspace
    tags = f"{project}/tags"
    tid = create(client, tags, "旧名称")
    url = f"{tags}/{tid}"
    members = f"/api/v1/datasets/{did}/assets"
    assert client.post(members, json={"asset_ids": [aid], "split": "val"}).is_success
    endpoints = [f"/api/v1/datasets/{did}/tags", f"/api/v1/assets/{aid}/tags"]
    for endpoint in endpoints:
        assert client.put(endpoint, json={"tag_ids": [tid]}).status_code == 200
    renamed = client.patch(url, json={"name": "夜班"}).json()
    assert renamed["dataset_count"] == renamed["asset_count"] == 1
    assert client.delete(url).status_code == 204
    assert client.get(tags).json() == []
    assert client.get(f"{project}/datasets").json()[0]["tags"] == []
    assert client.get(f"{project}/assets").json()["items"][0]["tags"] == []
    member = client.get(members).json()["items"][0]
    assert member["asset_id"] == aid and member["split"] == "val"
    with SessionLocal() as db:
        for model, target in ((DatasetTag, did), (AssetTag, aid)):
            row = db.get(model, (UUID(target), UUID(tid)), execution_options=INCLUDE_DELETED)
            assert row.is_deleted == 1 and row.deleted_by and row.deleted_at
        events = db.scalars(select(SystemEvent).where(SystemEvent.resource_id == tid))
        actions = {event.action: event for event in events}
        assert {"tag.create", "tag.rename", "tag.delete"} <= actions.keys()
        assert "夜班" in actions["tag.delete"].summary
        assert str(actions["tag.delete"].project_id) == project.split("/")[-1]
        user = db.scalar(select(User).where(User.username == client.headers["X-User-Id"]))
        user.is_platform_admin = True
        db.commit()
    restore = "/api/v1/admin/rows/restore"
    payload = {"table": "tags", "pk": tid}
    assert client.post(restore, json=payload).status_code == 204
    restored = client.get(tags).json()[0]
    assert restored["id"] == tid and restored["dataset_count"] == restored["asset_count"] == 0
    for endpoint in endpoints:
        assert client.get(endpoint).json() == []
        assert client.put(endpoint, json={"tag_ids": [tid]}).json()[0]["id"] == tid
    assert client.post("/api/v1/admin/rows/soft-delete", json=payload).status_code == 204
    assert client.post(restore, json=payload).status_code == 204
    assert all(client.get(endpoint).json() == [] for endpoint in endpoints)
    assert client.delete(url).status_code == 204
    create(client, tags, "夜班")
    assert client.post(restore, json=payload).status_code == 409


def test_hidden_links_are_not_counted_but_are_removed(workspace):
    client, project, did, aid = workspace
    tags = f"{project}/tags"
    tid = create(client, tags, "隐藏对象")
    for path in (f"datasets/{did}", f"assets/{aid}"):
        assert client.put(f"/api/v1/{path}/tags", json={"tag_ids": [tid]}).is_success
    with SessionLocal() as db:
        mark_deleted(db.get(Dataset, UUID(did)), None)
        db.get(Asset, UUID(aid)).library_visible = False
        db.commit()
    row = client.get(tags).json()[0]
    assert row["asset_count"] == row["dataset_count"] == 0
    assert client.delete(f"{tags}/{tid}").status_code == 204
    with SessionLocal() as db:
        for model, target in ((DatasetTag, did), (AssetTag, aid)):
            link = db.get(model, (UUID(target), UUID(tid)), execution_options=INCLUDE_DELETED)
            assert link.is_deleted == 1
