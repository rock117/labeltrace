"""验收：mock 训练 → 模型列表 → mock 推测 → predictions 分页可见。"""

from __future__ import annotations

import time

from fastapi.testclient import TestClient

from app.main import app
from tests.page_items import page_items


def _h(user: str) -> dict[str, str]:
    return {"X-User-Id": user}


def _wait_train(client: TestClient, run_id: str, user: str) -> dict:
    row = None
    for _ in range(80):
        row = client.get(
            f"/api/v1/training-runs/{run_id}", headers=_h(user)
        ).json()
        if row["status"] in ("succeeded", "failed"):
            break
        time.sleep(0.15)
    assert row is not None
    return row


def _wait_infer(client: TestClient, run_id: str, user: str) -> dict:
    row = None
    for _ in range(80):
        row = client.get(
            f"/api/v1/inference-runs/{run_id}", headers=_h(user)
        ).json()
        if row["status"] in ("succeeded", "failed"):
            break
        time.sleep(0.15)
    assert row is not None
    return row


def test_mock_train_model_infer_predictions_page() -> None:
    png = b"\x89PNG\r\n\x1a\n" + b"\x04" * 64
    user = "ml-verify"
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects",
            json={"name": "ml验收"},
            headers=_h(user),
        ).json()["id"]
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "图库"},
            headers=_h(user),
        ).json()["id"]
        img = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h(user),
            files={"file": ("a.png", png, "image/png")},
        )
        assert img.status_code == 201, img.text
        asset_id = img.json()["id"]

        ds = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={"name": "训推集", "enabled_annotation_types": ["rect"]},
            headers=_h(user),
        ).json()["id"]
        cid = client.post(
            f"/api/v1/projects/{pid}/classes",
            json={"name": "目标"},
            headers=_h(user),
        ).json()["id"]
        assert (
            client.put(
                f"/api/v1/datasets/{ds}/classes",
                json={"classIds": [cid]},
                headers=_h(user),
            ).status_code
            == 200
        )
        client.post(
            f"/api/v1/datasets/{ds}/assets",
            json={"asset_ids": [asset_id]},
            headers=_h(user),
        )
        assert (
            client.put(
                f"/api/v1/datasets/{ds}/assets/{asset_id}/annotation",
                headers=_h(user),
                json={
                    "shapes": {
                        "format": "xyxy_abs",
                        "items": [
                            {
                                "type": "rect",
                                "classId": cid,
                                "bbox": [1, 1, 20, 20],
                            }
                        ],
                    },
                    "status": "ready",
                },
            ).status_code
            == 200
        )

        ver = client.post(
            f"/api/v1/datasets/{ds}/versions",
            headers=_h(user),
            json={"name": "v-ml", "note": "mock train"},
        )
        assert ver.status_code == 201, ver.text
        version_id = ver.json()["id"]

        train = client.post(
            f"/api/v1/versions/{version_id}/training-runs",
            headers=_h(user),
            json={"executor": "mock", "epochs": 1},
        )
        assert train.status_code == 201, train.text
        train_id = train.json()["id"]
        assert train.json()["status"] in ("queued", "running", "succeeded")

        finished = _wait_train(client, train_id, user)
        assert finished["status"] == "succeeded", finished
        assert finished.get("metrics")
        assert finished.get("model_id"), finished

        models = client.get(
            f"/api/v1/projects/{pid}/models",
            headers=_h(user),
            params={"limit": 40, "offset": 0},
        )
        assert models.status_code == 200, models.text
        model_items = page_items(models.json())
        assert models.json()["total"] >= 1
        model = next(
            (m for m in model_items if m["id"] == finished["model_id"]),
            None,
        )
        assert model is not None, models.json()
        assert model["source"] == "training"
        assert model["status"] == "ready"
        assert model["training_run_id"] == train_id
        assert model["version_id"] == version_id

        infer = client.post(
            f"/api/v1/projects/{pid}/inference-runs",
            headers=_h(user),
            json={
                "name": "mock库推测",
                "modelId": model["id"],
                "inputKind": "library",
                "inputRef": {"library_id": lib},
                "executor": "mock",
                "config": {"maxAssets": 10},
            },
        )
        assert infer.status_code == 201, infer.text
        infer_id = infer.json()["id"]

        infer_done = _wait_infer(client, infer_id, user)
        assert infer_done["status"] == "succeeded", infer_done
        assert infer_done.get("result_summary")

        preds = client.get(
            f"/api/v1/inference-runs/{infer_id}/predictions",
            headers=_h(user),
            params={"limit": 40, "offset": 0},
        )
        assert preds.status_code == 200, preds.text
        body = preds.json()
        assert "items" in body and "total" in body
        assert "limit" in body and "offset" in body
        assert body["total"] >= 1
        assert len(body["items"]) >= 1
        assert body["items"][0]["asset_id"] == asset_id
        assert isinstance(body["items"][0]["shapes"], list)
        assert len(body["items"][0]["shapes"]) >= 1
