"""数据集进度：assist_accepted_at、成员列表 AI/无目标筛选与计数。"""

from __future__ import annotations

from uuid import UUID

from fastapi.testclient import TestClient

from app.db.session import SessionLocal
from app.main import app
from app.models.annotation import Annotation
from app.models.assist_suggestion import AssistSuggestion
from app.models.dataset_asset import DatasetAsset


def _h(u: str) -> dict[str, str]:
    return {"X-User-Id": u}


def _seed(client: TestClient, user: str) -> tuple[str, str, str, str]:
    png_a = b"\x89PNG\r\n\x1a\n" + b"\x05" * 48
    png_b = b"\x89PNG\r\n\x1a\n" + b"\x06" * 48
    pid = client.post(
        "/api/v1/projects", json={"name": "prog"}, headers=_h(user)
    ).json()["id"]
    lib = client.post(
        f"/api/v1/projects/{pid}/libraries",
        json={"name": "L"},
        headers=_h(user),
    ).json()["id"]
    a1 = client.post(
        f"/api/v1/libraries/{lib}/assets",
        headers=_h(user),
        files={"file": ("a.png", png_a, "image/png")},
    ).json()["id"]
    a2 = client.post(
        f"/api/v1/libraries/{lib}/assets",
        headers=_h(user),
        files={"file": ("b.png", png_b, "image/png")},
    ).json()["id"]
    ds = client.post(
        f"/api/v1/projects/{pid}/datasets",
        json={"name": "D", "enabled_annotation_types": ["rect"]},
        headers=_h(user),
    ).json()["id"]
    cid = client.post(
        f"/api/v1/projects/{pid}/classes",
        json={"name": "person"},
        headers=_h(user),
    ).json()["id"]
    client.put(
        f"/api/v1/datasets/{ds}/classes",
        json={"classIds": [cid]},
        headers=_h(user),
    )
    client.post(
        f"/api/v1/datasets/{ds}/assets",
        json={"asset_ids": [a1, a2]},
        headers=_h(user),
    )
    return ds, a1, a2, cid


def test_accept_sets_assist_accepted_and_list_filters() -> None:
    user = "prog-acc"
    with TestClient(app) as client:
        ds, a1, a2, cid = _seed(client, user)
        db = SessionLocal()
        try:
            db.add(
                AssistSuggestion(
                    dataset_id=UUID(ds),
                    asset_id=UUID(a1),
                    source="image",
                    items=[
                        {
                            "type": "rect",
                            "bbox": [1, 2, 30, 40],
                            "score": 0.9,
                            "labelHint": "person",
                            "classId": cid,
                        }
                    ],
                    model_id="test",
                    created_by=user,
                )
            )
            db.add(
                Annotation(
                    dataset_id=UUID(ds),
                    asset_id=UUID(a2),
                    shapes={"format": "xyxy_abs", "items": []},
                    status="ready",
                    updated_by=user,
                )
            )
            db.commit()
        finally:
            db.close()

        page = client.get(
            f"/api/v1/datasets/{ds}/assets?limit=60&offset=0",
            headers=_h(user),
        )
        assert page.status_code == 200, page.text
        body = page.json()
        counts = body["status_counts"]
        assert counts["all"] == 2
        assert counts["has_assist_suggestion"] == 1
        assert counts["assist_accepted"] == 0
        assert counts["ready_empty"] == 1
        by_id = {m["asset_id"]: m for m in body["items"]}
        assert by_id[a1]["has_assist_suggestion"] is True
        assert by_id[a1]["assist_accepted"] is False
        assert by_id[a2]["annotation_status"] == "ready"

        sug = client.get(
            f"/api/v1/datasets/{ds}/assets?assist=suggestion",
            headers=_h(user),
        ).json()
        assert sug["total"] == 1
        assert sug["items"][0]["asset_id"] == a1

        empty = client.get(
            f"/api/v1/datasets/{ds}/assets?ann_status=ready_empty",
            headers=_h(user),
        ).json()
        assert empty["total"] == 1
        assert empty["items"][0]["asset_id"] == a2

        acc = client.post(
            f"/api/v1/datasets/{ds}/assets/{a1}/assist-suggestions/accept",
            headers=_h(user),
            json={"indices": [0]},
        )
        assert acc.status_code == 200, acc.text

        db = SessionLocal()
        try:
            member = db.get(DatasetAsset, (UUID(ds), UUID(a1)))
            assert member is not None
            assert member.assist_accepted_at is not None
        finally:
            db.close()

        after = client.get(
            f"/api/v1/datasets/{ds}/assets?assist=accepted",
            headers=_h(user),
        ).json()
        assert after["total"] == 1
        assert after["items"][0]["asset_id"] == a1
        assert after["items"][0]["assist_accepted"] is True
        assert after["status_counts"]["assist_accepted"] == 1
        # 接受后建议被清掉
        assert after["status_counts"]["has_assist_suggestion"] == 0


def test_assets_page_preview_shapes_and_class_counts() -> None:
    user = "prog-prev"
    with TestClient(app) as client:
        ds, a1, a2, cid = _seed(client, user)
        pid = client.get(f"/api/v1/datasets/{ds}", headers=_h(user)).json()[
            "project_id"
        ]
        c2 = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "hat", "color": "#AA5500"},
            headers=_h(user),
        ).json()["id"]
        put = client.put(
            f"/api/v1/datasets/{ds}/assets/{a1}/annotation",
            headers=_h(user),
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [
                        {
                            "type": "rect",
                            "classId": cid,
                            "bbox": [10, 20, 100, 200],
                        },
                        {
                            "type": "rect",
                            "classId": c2,
                            "bbox": [5, 5, 40, 40],
                        },
                        {
                            "type": "rect",
                            "classId": cid,
                            "bbox": [50, 50, 60, 70],
                        },
                    ],
                },
                "status": "draft",
            },
        )
        assert put.status_code == 200, put.text
        page = client.get(
            f"/api/v1/datasets/{ds}/assets?limit=60&offset=0",
            headers=_h(user),
        )
        assert page.status_code == 200, page.text
        body = page.json()
        by_id = {m["asset_id"]: m for m in body["items"]}
        shapes = by_id[a1].get("preview_shapes") or []
        assert len(shapes) == 3
        first = shapes[0]
        assert (first.get("classId") or first.get("class_id")) == cid
        assert first.get("bbox") == [10.0, 20.0, 100.0, 200.0]
        assert by_id[a2].get("preview_shapes") in ([], None) or len(
            by_id[a2].get("preview_shapes") or []
        ) == 0
        counts = body.get("class_counts") or []
        assert len(counts) == 2
        top = counts[0]
        assert (top.get("classId") or top.get("class_id")) == cid
        assert top["count"] == 2
        assert top["name"] == "person"
        assert counts[1]["count"] == 1
        assert counts[1]["name"] == "hat"

        only_hat = client.get(
            f"/api/v1/datasets/{ds}/assets?limit=60&offset=0&class_id={c2}",
            headers=_h(user),
        )
        assert only_hat.status_code == 200, only_hat.text
        hat_body = only_hat.json()
        assert hat_body["total"] == 1
        assert hat_body["items"][0]["asset_id"] == a1
        # class_counts 不受 class_id 筛选影响，仍含两类
        assert len(hat_body.get("class_counts") or []) == 2

        with_draft = client.get(
            f"/api/v1/datasets/{ds}/assets?ann_status=draft&class_id={cid}",
            headers=_h(user),
        )
        assert with_draft.status_code == 200, with_draft.text
        assert with_draft.json()["total"] == 1
        assert with_draft.json()["items"][0]["asset_id"] == a1
