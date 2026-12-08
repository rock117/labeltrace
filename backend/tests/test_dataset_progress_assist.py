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
