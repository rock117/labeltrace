"""标注 ready / in_review 与 review_mode。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services.ann_status import (
    complete_status_for_mode,
    is_ready,
    normalize_ann_status,
)

PNG = b"\x89PNG\r\n\x1a\n" + b"\x02" * 40


def _h(u: str) -> dict[str, str]:
    return {"X-User-Id": u}


def test_ann_status_helpers() -> None:
    assert normalize_ann_status("submitted") == "ready"
    assert normalize_ann_status("ready") == "ready"
    assert is_ready("submitted")
    assert complete_status_for_mode("off") == "ready"
    assert complete_status_for_mode("on") == "in_review"


def test_review_mode_gate_and_approve() -> None:
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects",
            json={"name": "审核测"},
            headers=_h("rev-owner"),
        ).json()["id"]
        client.post(
            f"/api/v1/projects/{pid}/members",
            json={"user_id": "rev-ann", "roles": ["annotator"]},
            headers=_h("rev-owner"),
        )
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "库"},
            headers=_h("rev-owner"),
        ).json()["id"]
        aid = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h("rev-owner"),
            files={"file": ("a.png", PNG, "image/png")},
        ).json()["id"]
        cid = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "人"},
            headers=_h("rev-owner"),
        ).json()["id"]
        # 先建类再建集，创建集会启用全部项目类别
        ds = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={"name": "集", "reviewMode": "on"},
            headers=_h("rev-owner"),
        ).json()
        assert ds.get("review_mode") == "on", ds
        did = ds["id"]
        client.post(
            f"/api/v1/datasets/{did}/assets",
            json={"asset_ids": [aid]},
            headers=_h("rev-owner"),
        )
        roster = client.get(
            f"/api/v1/projects/{pid}/members", headers=_h("rev-owner")
        ).json()
        uid_ann = next(m["user_id"] for m in roster if m["username"] == "rev-ann")
        client.post(
            f"/api/v1/datasets/{did}/assignments",
            json={"assetIds": [aid], "assigneeUserId": uid_ann},
            headers=_h("rev-owner"),
        )
        shapes = {
            "format": "xyxy_abs",
            "items": [
                {"type": "rect", "classId": cid, "bbox": [1, 1, 5, 5]},
            ],
        }
        bad = client.put(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation",
            json={"shapes": shapes, "status": "ready"},
            headers=_h("rev-ann"),
        )
        assert bad.status_code == 403, bad.text
        ok = client.put(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation",
            json={"shapes": shapes, "status": "in_review"},
            headers=_h("rev-ann"),
        )
        assert ok.status_code == 200, ok.text
        assert ok.json()["status"] == "in_review"
        pub = client.post(
            f"/api/v1/datasets/{did}/versions",
            json={"name": "v1"},
            headers=_h("rev-owner"),
        )
        assert pub.status_code == 422, pub.text
        ap = client.post(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation/approve",
            headers=_h("rev-owner"),
        )
        assert ap.status_code == 200, ap.text
        assert ap.json()["status"] == "ready"
        pub2 = client.post(
            f"/api/v1/datasets/{did}/versions",
            json={"name": "v1"},
            headers=_h("rev-owner"),
        )
        assert pub2.status_code == 201, pub2.text


def test_reject_returns_draft() -> None:
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects",
            json={"name": "驳回测"},
            headers=_h("rej-owner"),
        ).json()["id"]
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "库"},
            headers=_h("rej-owner"),
        ).json()["id"]
        aid = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h("rej-owner"),
            files={"file": ("b.png", PNG + b"\x01", "image/png")},
        ).json()["id"]
        cid = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "物"},
            headers=_h("rej-owner"),
        ).json()["id"]
        did = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={"name": "集", "reviewMode": "on"},
            headers=_h("rej-owner"),
        ).json()["id"]
        client.post(
            f"/api/v1/datasets/{did}/assets",
            json={"asset_ids": [aid]},
            headers=_h("rej-owner"),
        )
        # owner 可写入 in_review
        client.put(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [
                        {"type": "rect", "classId": cid, "bbox": [1, 1, 4, 4]}
                    ],
                },
                "status": "in_review",
            },
            headers=_h("rej-owner"),
        )
        rj = client.post(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation/reject",
            headers=_h("rej-owner"),
        )
        assert rj.status_code == 200, rj.text
        assert rj.json()["status"] == "draft"
        assert len(rj.json()["shapes"]["items"]) == 1
