"""标注 ready / in_review / rejected 与 review_mode。"""

from __future__ import annotations

from fastapi.testclient import TestClient

from app.main import app
from app.services.ann_status import (
    coerce_ann_status,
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
    assert normalize_ann_status("rejected") == "rejected"
    assert is_ready("submitted")
    assert complete_status_for_mode("off") == "ready"
    assert complete_status_for_mode("on") == "in_review"
    assert complete_status_for_mode("on", as_owner=True) == "ready"
    assert coerce_ann_status("draft", rejected_at=None) == "ready"
    from datetime import datetime, timezone

    assert (
        coerce_ann_status("draft", rejected_at=datetime.now(timezone.utc))
        == "rejected"
    )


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


def test_owner_self_annotate_skips_review() -> None:
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects",
            json={"name": "自标免审"},
            headers=_h("own-owner"),
        ).json()["id"]
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "库"},
            headers=_h("own-owner"),
        ).json()["id"]
        aid = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h("own-owner"),
            files={"file": ("o.png", PNG + b"\x02", "image/png")},
        ).json()["id"]
        cid = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "类"},
            headers=_h("own-owner"),
        ).json()["id"]
        did = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={"name": "集", "reviewMode": "on"},
            headers=_h("own-owner"),
        ).json()["id"]
        client.post(
            f"/api/v1/datasets/{did}/assets",
            json={"asset_ids": [aid]},
            headers=_h("own-owner"),
        )
        shapes = {
            "format": "xyxy_abs",
            "items": [
                {"type": "rect", "classId": cid, "bbox": [1, 1, 6, 6]},
            ],
        }
        put = client.put(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation",
            json={"shapes": shapes, "status": "ready"},
            headers=_h("own-owner"),
        )
        assert put.status_code == 200, put.text
        assert put.json()["status"] == "ready"


def test_reject_to_rejected_with_reason_and_batch() -> None:
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects",
            json={"name": "驳回测"},
            headers=_h("rej-owner"),
        ).json()["id"]
        client.post(
            f"/api/v1/projects/{pid}/members",
            json={"user_id": "rej-ann", "roles": ["annotator"]},
            headers=_h("rej-owner"),
        )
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
        roster = client.get(
            f"/api/v1/projects/{pid}/members", headers=_h("rej-owner")
        ).json()
        uid_ann = next(m["user_id"] for m in roster if m["username"] == "rej-ann")
        client.post(
            f"/api/v1/datasets/{did}/assignments",
            json={"assetIds": [aid], "assigneeUserId": uid_ann},
            headers=_h("rej-owner"),
        )
        shapes = {
            "format": "xyxy_abs",
            "items": [
                {"type": "rect", "classId": cid, "bbox": [1, 1, 4, 4]}
            ],
        }
        client.put(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation",
            json={"shapes": shapes, "status": "in_review"},
            headers=_h("rej-ann"),
        )
        rj = client.post(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation/reject",
            json={"reason": "框偏了"},
            headers=_h("rej-owner"),
        )
        assert rj.status_code == 200, rj.text
        body = rj.json()
        assert body["status"] == "rejected"
        assert body["reject_reason"] == "框偏了"
        assert len(body["shapes"]["items"]) == 1

        # 标注员改完批量交审
        client.put(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation",
            json={"shapes": shapes, "status": "rejected"},
            headers=_h("rej-ann"),
        )
        batch = client.post(
            f"/api/v1/datasets/{did}/annotations/submit-rejected",
            headers=_h("rej-ann"),
        )
        assert batch.status_code == 200, batch.text
        assert batch.json()["updated"] == 1
        got = client.get(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation",
            headers=_h("rej-ann"),
        )
        assert got.json()["status"] == "in_review"
        # 再交审后仍保留最近一次打回原因；当前待改只看 status
        assert got.json()["reject_reason"] == "框偏了"
        assert got.json()["rejected_at"]

        # 批量通过
        ap = client.post(
            f"/api/v1/datasets/{did}/annotations/approve-in-review",
            headers=_h("rej-owner"),
        )
        assert ap.status_code == 200, ap.text
        assert ap.json()["updated"] == 1
        assert (
            client.get(
                f"/api/v1/datasets/{did}/assets/{aid}/annotation",
                headers=_h("rej-owner"),
            ).json()["status"]
            == "ready"
        )


def test_no_draft_status() -> None:
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects",
            json={"name": "无草稿"},
            headers=_h("nd-owner"),
        ).json()["id"]
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "库"},
            headers=_h("nd-owner"),
        ).json()["id"]
        aid = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h("nd-owner"),
            files={"file": ("c.png", PNG + b"\x03", "image/png")},
        ).json()["id"]
        cid = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "x"},
            headers=_h("nd-owner"),
        ).json()["id"]
        did = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={"name": "集"},
            headers=_h("nd-owner"),
        ).json()["id"]
        client.post(
            f"/api/v1/datasets/{did}/assets",
            json={"asset_ids": [aid]},
            headers=_h("nd-owner"),
        )
        bad = client.put(
            f"/api/v1/datasets/{did}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [
                        {"type": "rect", "classId": cid, "bbox": [1, 1, 2, 2]}
                    ],
                },
                "status": "draft",
            },
            headers=_h("nd-owner"),
        )
        assert bad.status_code == 422, bad.text
