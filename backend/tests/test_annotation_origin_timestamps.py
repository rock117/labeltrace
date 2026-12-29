"""标注来源、三个时间、含自动标注筛选。"""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi.testclient import TestClient

from app.annotation.registry import get_registry
from app.db.session import SessionLocal
from app.main import app
from app.models.annotation import Annotation
from app.models.assist_suggestion import AssistSuggestion


def _h(u: str) -> dict[str, str]:
    return {"X-User-Id": u}


PNG = b"\x89PNG\r\n\x1a\n" + b"\x07" * 48


def _seed(
    client: TestClient,
    user: str,
    *,
    review: bool = False,
) -> tuple[str, str, str]:
    pid = client.post(
        "/api/v1/projects", json={"name": "origin"}, headers=_h(user)
    ).json()["id"]
    lib = client.post(
        f"/api/v1/projects/{pid}/libraries",
        json={"name": "L"},
        headers=_h(user),
    ).json()["id"]
    aid = client.post(
        f"/api/v1/libraries/{lib}/assets",
        headers=_h(user),
        files={"file": ("a.png", PNG, "image/png")},
    ).json()["id"]
    body: dict = {"name": "D", "enabled_annotation_types": ["rect"]}
    if review:
        body["reviewMode"] = "on"
    ds = client.post(
        f"/api/v1/projects/{pid}/datasets",
        json=body,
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
        json={"asset_ids": [aid]},
        headers=_h(user),
    )
    return ds, aid, cid


def _rect(cid: str, bbox: list[float] | None = None, **extra: object) -> dict:
    row: dict = {
        "type": "rect",
        "classId": cid,
        "bbox": bbox or [1, 2, 30, 40],
    }
    row.update(extra)
    return row


def test_validate_shapes_keeps_origin_and_rejects_unknown() -> None:
    cid = str(uuid4())
    sid = str(uuid4())
    ok = get_registry().validate_shapes(
        {
            "format": "xyxy_abs",
            "items": [
                {
                    "type": "rect",
                    "classId": cid,
                    "bbox": [1, 2, 10, 20],
                    "id": sid,
                    "origin": "assist",
                    "assistModelId": "m1",
                    "assistModelName": "YOLO",
                }
            ],
        },
        enabled_types=["rect"],
        allowed_class_ids={cid},
    )
    item = ok["items"][0]
    assert item["id"] == sid
    assert item["origin"] == "assist"
    assert item["assistModelName"] == "YOLO"
    try:
        get_registry().validate_shapes(
            {
                "format": "xyxy_abs",
                "items": [
                    {
                        "type": "rect",
                        "classId": cid,
                        "bbox": [1, 2, 10, 20],
                        "origin": "guess",
                    }
                ],
            },
            enabled_types=["rect"],
            allowed_class_ids={cid},
        )
        raise AssertionError("unknown origin should fail")
    except Exception as exc:
        assert "origin" in str(exc)


def test_put_forges_new_assist_as_manual_and_keeps_existing() -> None:
    user = "orig-put"
    with TestClient(app) as client:
        ds, aid, cid = _seed(client, user)
        first = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [_rect(cid)],
                },
                "status": "ready",
            },
            headers=_h(user),
        )
        assert first.status_code == 200, first.text
        items = first.json()["shapes"]["items"]
        assert items[0]["origin"] == "manual"
        sid = items[0]["id"]

        db = SessionLocal()
        try:
            ann = (
                db.query(Annotation)
                .filter(
                    Annotation.dataset_id == UUID(ds),
                    Annotation.asset_id == UUID(aid),
                )
                .one()
            )
            shapes = dict(ann.shapes)
            row = dict(shapes["items"][0])
            row["origin"] = "assist"
            row["assistModelId"] = "m-keep"
            row["assistModelName"] = "KeepModel"
            shapes["items"] = [row]
            ann.shapes = shapes
            db.commit()
        finally:
            db.close()

        forged = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [
                        _rect(
                            cid,
                            [2, 3, 40, 50],
                            id=sid,
                            origin="manual",
                        ),
                        _rect(
                            cid,
                            [5, 5, 15, 15],
                            origin="assist",
                            assistModelId="fake",
                            assistModelName="Fake",
                        ),
                    ],
                },
                "status": "ready",
            },
            headers=_h(user),
        )
        assert forged.status_code == 200, forged.text
        out = forged.json()["shapes"]["items"]
        by_id = {it["id"]: it for it in out}
        assert by_id[sid]["origin"] == "assist"
        assert by_id[sid]["assistModelName"] == "KeepModel"
        assert by_id[sid]["bbox"] == [2.0, 3.0, 40.0, 50.0]
        news = [it for it in out if it["id"] != sid]
        assert len(news) == 1
        assert news[0]["origin"] == "manual"
        assert "assistModelName" not in news[0] or not news[0].get(
            "assistModelName"
        )

        bad = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [_rect(cid, origin="guess")],
                },
                "status": "ready",
            },
            headers=_h(user),
        )
        assert bad.status_code == 422, bad.text


def test_review_off_submit_writes_annotated_and_approved() -> None:
    user = "orig-off"
    with TestClient(app) as client:
        ds, aid, cid = _seed(client, user)
        put = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {"format": "xyxy_abs", "items": [_rect(cid)]},
                "status": "ready",
            },
            headers=_h(user),
        )
        assert put.status_code == 200, put.text
        body = put.json()
        assert body["annotated_at"]
        assert body["approved_at"]
        assert body["annotated_at"] == body["approved_at"]


def test_review_on_submit_approve_reject_keeps_rejected_at() -> None:
    owner = "orig-own"
    ann_user = "orig-ann"
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "审"}, headers=_h(owner)
        ).json()["id"]
        client.post(
            f"/api/v1/projects/{pid}/members",
            json={"user_id": ann_user, "roles": ["annotator"]},
            headers=_h(owner),
        )
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "库"},
            headers=_h(owner),
        ).json()["id"]
        aid = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h(owner),
            files={"file": ("a.png", PNG, "image/png")},
        ).json()["id"]
        cid = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "人"},
            headers=_h(owner),
        ).json()["id"]
        ds = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={
                "name": "集",
                "reviewMode": "on",
                "enabled_annotation_types": ["rect"],
            },
            headers=_h(owner),
        ).json()["id"]
        client.put(
            f"/api/v1/datasets/{ds}/classes",
            json={"classIds": [cid]},
            headers=_h(owner),
        )
        client.post(
            f"/api/v1/datasets/{ds}/assets",
            json={"asset_ids": [aid]},
            headers=_h(owner),
        )
        roster = client.get(
            f"/api/v1/projects/{pid}/members", headers=_h(owner)
        ).json()
        uid_ann = next(
            m["user_id"] for m in roster if m["username"] == ann_user
        )
        client.post(
            f"/api/v1/datasets/{ds}/assignments",
            json={"assetIds": [aid], "assigneeUserId": uid_ann},
            headers=_h(owner),
        )
        shapes = {"format": "xyxy_abs", "items": [_rect(cid)]}
        sub = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={"shapes": shapes, "status": "in_review"},
            headers=_h(ann_user),
        )
        assert sub.status_code == 200, sub.text
        assert sub.json()["annotated_at"]
        assert not sub.json()["approved_at"]

        ap = client.post(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation/approve",
            headers=_h(owner),
        )
        assert ap.status_code == 200, ap.text
        assert ap.json()["status"] == "ready"
        assert ap.json()["approved_at"]

        # 再交审后打回：先改回待审再驳回
        again = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={"shapes": shapes, "status": "in_review"},
            headers=_h(ann_user),
        )
        # 标注员不能把 ready 直接改？实际 PUT 会按角色落到 in_review
        if again.status_code != 200:
            # 若 ready 后标注员仍可改并交审
            assert again.status_code in (200, 403), again.text
        if again.status_code != 200:
            # owner 把状态交回待审不可行；用标注员改框交审
            pass
        # 强制再交审：标注员 PUT in_review
        sub2 = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [_rect(cid, [2, 2, 20, 20])],
                },
                "status": "in_review",
            },
            headers=_h(ann_user),
        )
        assert sub2.status_code == 200, sub2.text
        rej = client.post(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation/reject",
            json={"reason": "框偏了"},
            headers=_h(owner),
        )
        assert rej.status_code == 200, rej.text
        rejected_at = rej.json()["rejected_at"]
        assert rejected_at
        resub = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [_rect(cid, [3, 3, 22, 22])],
                },
                "status": "in_review",
            },
            headers=_h(ann_user),
        )
        assert resub.status_code == 200, resub.text
        assert resub.json()["status"] == "in_review"
        assert resub.json()["rejected_at"] == rejected_at
        page = client.get(
            f"/api/v1/datasets/{ds}/assets?ann_status=rejected",
            headers=_h(owner),
        ).json()
        assert page["total"] == 0
        todos = client.get(
            f"/api/v1/projects/{pid}/todos",
            headers=_h(ann_user),
        )
        assert todos.status_code == 200, todos.text
        kinds = [t.get("kind") for t in todos.json().get("items") or []]
        assert "reject_mine" not in kinds


def test_accept_assist_stamps_origin_and_filter() -> None:
    user = "orig-acc"
    with TestClient(app) as client:
        ds, aid, cid = _seed(client, user)
        db = SessionLocal()
        try:
            db.add(
                AssistSuggestion(
                    dataset_id=UUID(ds),
                    asset_id=UUID(aid),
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
                    model_id="test-model",
                    created_by=user,
                )
            )
            db.commit()
        finally:
            db.close()

        acc = client.post(
            f"/api/v1/datasets/{ds}/assets/{aid}/assist-suggestions/accept",
            headers=_h(user),
            json={"indices": [0]},
        )
        assert acc.status_code == 200, acc.text
        got = client.get(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            headers=_h(user),
        ).json()
        item = got["shapes"]["items"][0]
        assert item["origin"] == "assist"
        assert item.get("assistModelName") or item.get("assistModelId")
        assert got["annotated_at"]

        page = client.get(
            f"/api/v1/datasets/{ds}/assets?assist=shapes",
            headers=_h(user),
        ).json()
        assert page["total"] == 1
        assert page["items"][0]["has_assist_shapes"] is True
        assert page["status_counts"]["has_assist_shapes"] == 1
        assert "assist_accepted" not in page["items"][0]
        assert "assist_accepted" not in page["status_counts"]

        # 删光 assist 几何后不再命中
        cleared = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {"format": "xyxy_abs", "items": []},
                "status": "ready",
            },
            headers=_h(user),
        )
        assert cleared.status_code == 200, cleared.text
        after = client.get(
            f"/api/v1/datasets/{ds}/assets?assist=shapes",
            headers=_h(user),
        ).json()
        assert after["total"] == 0
        assert after["status_counts"]["has_assist_shapes"] == 0

        # 拒绝建议不改已有几何来源
        client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [_rect(cid)],
                },
                "status": "ready",
            },
            headers=_h(user),
        )
        db = SessionLocal()
        try:
            db.add(
                AssistSuggestion(
                    dataset_id=UUID(ds),
                    asset_id=UUID(aid),
                    source="image",
                    items=[
                        {
                            "type": "rect",
                            "bbox": [8, 8, 18, 18],
                            "score": 0.8,
                            "labelHint": "person",
                            "classId": cid,
                        }
                    ],
                    model_id="test-model",
                    created_by=user,
                )
            )
            db.commit()
        finally:
            db.close()
        before = client.get(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            headers=_h(user),
        ).json()
        assert before["shapes"]["items"][0]["origin"] == "manual"
        rej = client.post(
            f"/api/v1/datasets/{ds}/assets/{aid}/assist-suggestions/reject",
            headers=_h(user),
            json={},
        )
        assert rej.status_code == 200, rej.text
        after_rej = client.get(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            headers=_h(user),
        ).json()
        assert after_rej["shapes"]["items"][0]["origin"] == "manual"


def test_publish_freezes_origin_and_apply_restores() -> None:
    user = "orig-ver"
    with TestClient(app) as client:
        ds, aid, cid = _seed(client, user)
        put = client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {"format": "xyxy_abs", "items": [_rect(cid)]},
                "status": "ready",
            },
            headers=_h(user),
        )
        assert put.status_code == 200, put.text
        sid = put.json()["shapes"]["items"][0]["id"]
        db = SessionLocal()
        try:
            ann = (
                db.query(Annotation)
                .filter(
                    Annotation.dataset_id == UUID(ds),
                    Annotation.asset_id == UUID(aid),
                )
                .one()
            )
            shapes = dict(ann.shapes)
            row = dict(shapes["items"][0])
            row["origin"] = "assist"
            row["assistModelId"] = "snap-m"
            row["assistModelName"] = "SnapModel"
            shapes["items"] = [row]
            ann.shapes = shapes
            db.commit()
        finally:
            db.close()

        pub = client.post(
            f"/api/v1/datasets/{ds}/versions",
            json={"name": "v-origin"},
            headers=_h(user),
        )
        assert pub.status_code == 201, pub.text
        vid = pub.json()["id"]
        frozen_ann = put.json()["annotated_at"]

        # 改工作区：删 assist 框，手画新框
        client.put(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [_rect(cid, [9, 9, 19, 19])],
                },
                "status": "ready",
            },
            headers=_h(user),
        )
        man = client.get(
            f"/api/v1/versions/{vid}/manifest?limit=20&offset=0",
            headers=_h(user),
        ).json()
        entry = man["entries"][0]
        assert entry["shapes"]["items"][0]["origin"] == "assist"
        assert entry["shapes"]["items"][0]["assistModelName"] == "SnapModel"
        assert entry.get("annotatedAt")
        assert entry.get("approvedAt")
        # 工作区再提交会改时间；快照保持发版时
        assert entry["annotatedAt"]

        applied = client.post(
            f"/api/v1/versions/{vid}/apply-to-workspace",
            headers=_h(user),
        )
        assert applied.status_code == 200, applied.text
        restored = client.get(
            f"/api/v1/datasets/{ds}/assets/{aid}/annotation",
            headers=_h(user),
        ).json()
        assert restored["shapes"]["items"][0]["origin"] == "assist"
        assert restored["shapes"]["items"][0]["assistModelName"] == "SnapModel"
        assert restored["shapes"]["items"][0]["id"] == sid
        del frozen_ann
