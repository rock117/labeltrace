"""辅助模型目录 Admin CRUD + 标注可读列表 + modelId 校验。"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models.user import User


def _h(u: str) -> dict[str, str]:
    return {"X-User-Id": u}


def _promote(username: str) -> None:
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.username == username))
        assert user is not None
        user.is_platform_admin = True
        db.commit()
    finally:
        db.close()


def test_admin_crud_and_public_list(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    wt = tmp_path / "y.pt"
    wt.write_bytes(b"x" * 16)
    admin = f"am-admin-{uuid4().hex[:8]}"
    outsider = f"am-out-{uuid4().hex[:8]}"

    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/projects", json={"name": "a"}, headers=_h(admin)
            ).status_code
            == 201
        )
        assert (
            client.post(
                "/api/v1/projects", json={"name": "b"}, headers=_h(outsider)
            ).status_code
            == 201
        )
        _promote(admin)

        denied = client.post(
            "/api/v1/admin/assist-models",
            headers=_h(outsider),
            json={
                "slug": f"s-{uuid4().hex[:6]}",
                "displayName": "Nope",
                "kind": "detect",
                "weightPath": str(wt),
            },
        )
        assert denied.status_code == 403, denied.text

        created = client.post(
            "/api/v1/admin/assist-models/upload",
            headers=_h(admin),
            data={
                "displayName": "YOLO A",
                "kind": "detect",
                "enabled": "true",
                "isDefault": "true",
            },
            files={"file": (wt.name, wt.read_bytes(), "application/octet-stream")},
        )
        assert created.status_code == 200, created.text
        mid = created.json()["id"]
        assert created.json()["source"] == "upload"

        listed = client.get(
            "/api/v1/admin/assist-models?limit=40&offset=0",
            headers=_h(admin),
        )
        assert listed.status_code == 200, listed.text
        assert any(i["id"] == mid for i in listed.json()["items"])

        pub = client.get(
            "/api/v1/assist-models?kind=detect&limit=40&offset=0",
            headers=_h(admin),
        )
        assert pub.status_code == 200, pub.text
        items = pub.json()["items"]
        assert any(i["id"] == mid for i in items)
        hit = next(i for i in items if i["id"] == mid)
        assert "weight_path" not in hit
        assert hit["weight_label"] == wt.name

        patched = client.patch(
            f"/api/v1/admin/assist-models/{mid}",
            headers=_h(admin),
            json={"enabled": False},
        )
        assert patched.status_code == 200, patched.text
        pub2 = client.get(
            "/api/v1/assist-models?kind=detect",
            headers=_h(admin),
        )
        assert all(i["id"] != mid for i in pub2.json()["items"])

        client.patch(
            f"/api/v1/admin/assist-models/{mid}",
            headers=_h(admin),
            json={"enabled": True},
        )
        deleted = client.delete(
            f"/api/v1/admin/assist-models/{mid}",
            headers=_h(admin),
        )
        assert deleted.status_code == 200, deleted.text

    get_settings.cache_clear()


def test_upload_auto_slug_and_ml_pickable(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings
    from app.models.ml_model import MlModel
    from app.models.ml_model_file import MlModelFile

    get_settings.cache_clear()
    admin = f"am-up-{uuid4().hex[:8]}"

    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "pick-proj"}, headers=_h(admin)
        ).json()["id"]
        _promote(admin)

        up = client.post(
            "/api/v1/admin/assist-models/upload",
            headers=_h(admin),
            data={
                "displayName": "Uploaded YOLO",
                "kind": "detect",
                "enabled": "true",
            },
            files={"file": ("w.pt", b"weight-bytes", "application/octet-stream")},
        )
        assert up.status_code == 200, up.text
        body = up.json()
        assert body["source"] == "upload"
        assert body["slug"]
        assert body["display_name"] == "Uploaded YOLO"

        db = SessionLocal()
        try:
            ml = MlModel(
                id=uuid4(),
                project_id=pid,
                name="Train Out",
                source="training",
                status="ready",
                framework="yolo",
                format="pt",
                created_by=admin,
            )
            db.add(ml)
            db.flush()
            db.add(
                MlModelFile(
                    id=uuid4(),
                    model_id=ml.id,
                    kind="weights",
                    filename="best.pt",
                    storage_backend="local",
                    storage_key=f"ml/{ml.id}/best.pt",
                    size_bytes=12,
                )
            )
            db.commit()
            mid = str(ml.id)
        finally:
            db.close()

        pick = client.get(
            "/api/v1/admin/ml-models-pickable?limit=40&offset=0",
            headers=_h(admin),
        )
        assert pick.status_code == 200, pick.text
        assert any(i["id"] == mid for i in pick.json()["items"])

        linked = client.post(
            "/api/v1/admin/assist-models/from-ml-model",
            headers=_h(admin),
            json={"mlModelId": mid, "kind": "detect", "enabled": True},
        )
        assert linked.status_code == 200, linked.text
        assert linked.json()["source"] == "ml_model"
        assert linked.json()["slug"]

        # path 登记仍可 API 创建，但不进入后台「模型列表」
        path_row = client.post(
            "/api/v1/admin/assist-models",
            headers=_h(admin),
            json={
                "slug": f"path-{uuid4().hex[:6]}",
                "displayName": "Path Only",
                "kind": "detect",
                "weightPath": str(tmp_path / "ghost.pt"),
            },
        )
        assert path_row.status_code == 200, path_row.text
        path_id = path_row.json()["id"]
        listed = client.get(
            "/api/v1/admin/assist-models?limit=200&offset=0",
            headers=_h(admin),
        )
        assert listed.status_code == 200, listed.text
        ids = {i["id"] for i in listed.json()["items"]}
        assert body["id"] in ids
        assert linked.json()["id"] in ids
        assert path_id not in ids

        # 测完软删本用例创建的目录项
        for mid_del in (body["id"], linked.json()["id"], path_id):
            client.delete(
                f"/api/v1/admin/assist-models/{mid_del}",
                headers=_h(admin),
            )

        # segment：双 ONNX 上传
        seg = client.post(
            "/api/v1/admin/assist-models/upload",
            headers=_h(admin),
            data={
                "displayName": "SAM Tiny",
                "kind": "segment",
                "enabled": "true",
            },
            files={
                "encoder": (
                    "sam.encoder.onnx",
                    b"enc-bytes",
                    "application/octet-stream",
                ),
                "decoder": (
                    "sam.decoder.onnx",
                    b"dec-bytes",
                    "application/octet-stream",
                ),
            },
        )
        assert seg.status_code == 200, seg.text
        assert seg.json()["kind"] == "segment"
        assert seg.json()["source"] == "upload"
        assert ".encoder.onnx" in seg.json()["weight_path"]
        pub_seg = client.get(
            "/api/v1/assist-models?kind=segment&limit=40&offset=0",
            headers=_h(admin),
        )
        assert pub_seg.status_code == 200, pub_seg.text
        assert any(i["id"] == seg.json()["id"] for i in pub_seg.json()["items"])
        client.delete(
            f"/api/v1/admin/assist-models/{seg.json()['id']}",
            headers=_h(admin),
        )

        # segment 缺 decoder 应失败
        bad_seg = client.post(
            "/api/v1/admin/assist-models/upload",
            headers=_h(admin),
            data={"displayName": "Bad SAM", "kind": "segment"},
            files={
                "encoder": (
                    "a.encoder.onnx",
                    b"enc",
                    "application/octet-stream",
                ),
            },
        )
        assert bad_seg.status_code == 422, bad_seg.text

    get_settings.cache_clear()


def test_preset_list_and_install(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from uuid import UUID as _UUID

    from sqlalchemy import select, update

    from app.core.config import get_settings
    from app.db.session import SessionLocal
    from app.db.soft_delete import INCLUDE_DELETED
    from app.jobs.base import JobBackend
    from app.jobs.service import JobService, get_job_service, reset_job_backend
    from app.models.assist_model import AssistModel
    from app.models.job import Job
    from app.services import assist_presets as presets_mod
    from app.services.assist_presets import run_assist_preset_job

    get_settings.cache_clear()
    presets_mod.load_presets.cache_clear()

    def fake_resolve(filename: str, url: str | None = None) -> Path:
        dest = tmp_path / filename
        dest.parent.mkdir(parents=True, exist_ok=True)
        if not dest.is_file():
            dest.write_bytes(b"preset-weight")
        return dest

    monkeypatch.setattr(presets_mod, "resolve_weight", fake_resolve)

    class _NoopBackend(JobBackend):
        def enqueue(self, job_id, job_type, payload):  # noqa: ANN001
            return None

        def cancel(self, job_id) -> None:  # noqa: ANN001
            return None

    # 先挂 Noop，避免 TestClient 启动的 Pg worker 抢走残留任务并真下载
    reset_job_backend()
    noop = JobService(backend=_NoopBackend())
    app.dependency_overrides[get_job_service] = lambda: noop

    admin = f"am-preset-{uuid4().hex[:8]}"
    try:
      with TestClient(app) as client:
        # 停掉 lifespan 拉起的 Pg worker，并取消残留官方模型任务
        reset_job_backend()
        app.dependency_overrides[get_job_service] = lambda: noop
        db_clean = SessionLocal()
        try:
            db_clean.execute(
                update(Job)
                .where(
                    Job.job_type == "assist_preset_install",
                    Job.status.in_(("pending", "running")),
                )
                .values(status="cancelled", cancel_requested=True)
            )
            db_clean.commit()
        finally:
            db_clean.close()

        assert (
            client.post(
                "/api/v1/projects", json={"name": "p"}, headers=_h(admin)
            ).status_code
            == 201
        )
        _promote(admin)

        listed = client.get(
            "/api/v1/admin/assist-models/presets",
            headers=_h(admin),
        )
        assert listed.status_code == 200, listed.text
        items = listed.json()["items"]
        assert len(items) >= 10
        assert any(i.get("provider") for i in items)
        runnable = next(i for i in items if i.get("runnable"))
        pending = next(
            i
            for i in items
            if not i.get("runnable")
            and i.get("files")
            and any(
                f.get("role") != "huggingface"
                and "huggingface.co/" not in (f.get("url") or "")
                for f in i["files"]
            )
        )
        slug = runnable["slug"]

        # 清掉同 slug 残留（含软删），保证本用例可安装
        db_slug = SessionLocal()
        try:
            rows = db_slug.execute(
                select(AssistModel).where(AssistModel.slug == slug),
                execution_options=INCLUDE_DELETED,
            ).scalars().all()
            for r in rows:
                db_slug.delete(r)
            db_slug.commit()
        finally:
            db_slug.close()

        blocked = client.post(
            f"/api/v1/admin/assist-models/presets/{pending['slug']}/install",
            headers=_h(admin),
        )
        assert blocked.status_code == 422, blocked.text

        dl = client.post(
            f"/api/v1/admin/assist-models/presets/{pending['slug']}/download",
            headers=_h(admin),
        )
        assert dl.status_code == 200, dl.text
        assert dl.json()["job_id"]
        assert dl.json()["mode"] == "download"
        assert dl.json()["status"] == "pending"

        installed = client.post(
            f"/api/v1/admin/assist-models/presets/{slug}/install",
            headers=_h(admin),
        )
        assert installed.status_code == 200, installed.text
        body = installed.json()
        assert body["mode"] == "install"
        assert body["slug"] == slug
        job_id = body["job_id"]

        result = run_assist_preset_job(
            _UUID(job_id),
            {"mode": "install", "slug": slug, "actor_id": admin},
        )
        assert result["assist_model_id"]
        mid = result["assist_model_id"]

        pub = client.get(
            f"/api/v1/assist-models?kind={runnable['kind']}&limit=40&offset=0",
            headers=_h(admin),
        )
        assert pub.status_code == 200, pub.text
        assert any(i["id"] == mid for i in pub.json()["items"])

        again = client.post(
            f"/api/v1/admin/assist-models/presets/{slug}/install",
            headers=_h(admin),
        )
        assert again.status_code == 409, again.text

        status = client.get(
            "/api/v1/admin/assist-models/presets",
            headers=_h(admin),
        )
        assert status.status_code == 200
        hit = next(i for i in status.json()["items"] if i["slug"] == slug)
        assert hit["installed"] is True
        assert hit["assist_model_id"] == mid

        client.delete(
            f"/api/v1/admin/assist-models/{mid}",
            headers=_h(admin),
        )

    finally:
        app.dependency_overrides.pop(get_job_service, None)
        reset_job_backend()
        get_job_service.cache_clear()

    get_settings.cache_clear()
    presets_mod.load_presets.cache_clear()


def test_suggest_rejects_bad_model_id(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    monkeypatch.setenv("ASSIST_DETECT_MODEL_URL", "")
    from app.assist.detector import reset_assist_detector_cache
    from app.core.config import get_settings

    get_settings.cache_clear()
    reset_assist_detector_cache()

    png = b"\x89PNG\r\n\x1a\n" + b"\x05" * 48
    user = f"sug-{uuid4().hex[:6]}"
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "p"}, headers=_h(user)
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
        client.post(
            f"/api/v1/datasets/{ds}/assets",
            json={"asset_ids": [asset]},
            headers=_h(user),
        )
        r = client.post(
            f"/api/v1/datasets/{ds}/assist/suggest-image",
            headers=_h(user),
            json={"assetId": asset, "modelId": str(uuid4())},
        )
        assert r.status_code == 422, r.text
        detail = r.json().get("detail", "")
        assert any(x in detail for x in ("模型", "不存在", "未启用")), detail
    get_settings.cache_clear()
    reset_assist_detector_cache()
