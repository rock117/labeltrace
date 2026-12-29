"""AI 辅助 API：鉴权与缺权重错误；接受/拒绝形状变化（无真实权重时跳过推理）。"""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app
from app.db.session import SessionLocal
from app.models.assist_suggestion import AssistSuggestion


def _h(u: str) -> dict[str, str]:
    return {"X-User-Id": u}


def _seed_dataset(client: TestClient, user: str) -> tuple[str, str, str]:
    png = b"\x89PNG\r\n\x1a\n" + b"\x05" * 48
    pid = client.post(
        "/api/v1/projects", json={"name": "assist"}, headers=_h(user)
    ).json()["id"]
    lib = client.post(
        f"/api/v1/projects/{pid}/libraries",
        json={"name": "L"},
        headers=_h(user),
    ).json()["id"]
    asset = client.post(
        f"/api/v1/libraries/{lib}/assets",
        headers=_h(user),
        files={"file": ("a.png", png, "image/png")},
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
        json={"asset_ids": [asset]},
        headers=_h(user),
    )
    return ds, asset, cid


def test_suggest_image_empty_catalog_is_explicit(monkeypatch, tmp_path) -> None:
    """目录无启用检测模型时明确报错，不再走 ASSIST_* 权重路径。"""
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path / "empty"))
    monkeypatch.setenv("ASSIST_DETECT_WEIGHT_PATH", "")
    monkeypatch.setenv("ASSIST_DETECT_MODEL_URL", "")
    from app.core.config import get_settings
    from app.assist.detector import reset_assist_detector_cache
    from app.assist.yolo_onnx import reset_yolo_detector_cache
    from app.models.assist_model import AssistModel
    from sqlalchemy import update

    get_settings.cache_clear()
    reset_assist_detector_cache()
    reset_yolo_detector_cache()
    db = SessionLocal()
    try:
        db.execute(
            update(AssistModel)
            .where(AssistModel.kind == "detect")
            .values(enabled=False, is_default=False)
        )
        db.commit()
    finally:
        db.close()
    with TestClient(app) as client:
        ds, asset, _ = _seed_dataset(client, "assist-w")
        r = client.post(
            f"/api/v1/datasets/{ds}/assist/suggest-image",
            headers=_h("assist-w"),
            json={"assetId": asset, "conf": 0.25, "iou": 0.45},
        )
        assert r.status_code == 422, r.text
        detail = r.json().get("detail", "")
        assert "模型管理" in detail, detail
    get_settings.cache_clear()
    reset_assist_detector_cache()
    reset_yolo_detector_cache()


def test_accept_reject_suggestions() -> None:
    user = "assist-acc"
    with TestClient(app) as client:
        ds, asset, cid = _seed_dataset(client, user)
        db = SessionLocal()
        try:
            row = AssistSuggestion(
                dataset_id=uuid4() if False else __import__("uuid").UUID(ds),
                asset_id=__import__("uuid").UUID(asset),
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
            # fix ids
            from uuid import UUID

            row.dataset_id = UUID(ds)
            row.asset_id = UUID(asset)
            db.add(row)
            db.commit()
        finally:
            db.close()

        acc = client.post(
            f"/api/v1/datasets/{ds}/assets/{asset}/assist-suggestions/accept",
            headers=_h(user),
            json={"indices": [0]},
        )
        assert acc.status_code == 200, acc.text
        ann = client.get(
            f"/api/v1/datasets/{ds}/assets/{asset}/annotation",
            headers=_h(user),
        ).json()
        assert len(ann["shapes"]["items"]) >= 1
        assert ann["status"] == "ready"
        assert ann["shapes"]["items"][0]["origin"] == "assist"

        # 再插入建议后拒绝
        db = SessionLocal()
        try:
            from uuid import UUID

            row = AssistSuggestion(
                dataset_id=UUID(ds),
                asset_id=UUID(asset),
                source="image",
                items=[
                    {
                        "type": "rect",
                        "bbox": [5, 5, 10, 10],
                        "score": 0.5,
                        "labelHint": "person",
                        "classId": cid,
                    }
                ],
                model_id="test",
                created_by=user,
            )
            db.add(row)
            db.commit()
        finally:
            db.close()
        rej = client.post(
            f"/api/v1/datasets/{ds}/assets/{asset}/assist-suggestions/reject",
            headers=_h(user),
            json={},
        )
        assert rej.status_code == 200, rej.text
        got = client.get(
            f"/api/v1/datasets/{ds}/assets/{asset}/assist-suggestions",
            headers=_h(user),
        )
        assert got.status_code == 200
        assert got.json() is None


def test_accept_keeps_ready_status() -> None:
    """已就绪成员采纳建议后保留原状态，只更新 shapes 与来源。"""
    user = "assist-demote"
    with TestClient(app) as client:
        ds, asset, cid = _seed_dataset(client, user)
        put = client.put(
            f"/api/v1/datasets/{ds}/assets/{asset}/annotation",
            headers=_h(user),
            json={
                "shapes": {
                    "format": "xyxy_abs",
                    "items": [
                        {
                            "type": "rect",
                            "bbox": [0, 0, 10, 10],
                            "classId": cid,
                        }
                    ],
                },
                "status": "ready",
            },
        )
        assert put.status_code == 200, put.text
        assert put.json()["status"] == "ready"

        from uuid import UUID

        db = SessionLocal()
        try:
            db.add(
                AssistSuggestion(
                    dataset_id=UUID(ds),
                    asset_id=UUID(asset),
                    source="image",
                    items=[
                        {
                            "type": "rect",
                            "bbox": [20, 20, 40, 40],
                            "score": 0.8,
                            "labelHint": "person",
                            "classId": cid,
                        }
                    ],
                    model_id="test",
                    created_by=user,
                )
            )
            db.commit()
        finally:
            db.close()

        acc = client.post(
            f"/api/v1/datasets/{ds}/assets/{asset}/assist-suggestions/accept",
            headers=_h(user),
            json={"indices": [0]},
        )
        assert acc.status_code == 200, acc.text
        ann = client.get(
            f"/api/v1/datasets/{ds}/assets/{asset}/annotation",
            headers=_h(user),
        ).json()
        assert ann["status"] == "ready"
        assert len(ann["shapes"]["items"]) >= 2
        assert any(it.get("origin") == "assist" for it in ann["shapes"]["items"])
