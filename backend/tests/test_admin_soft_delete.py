"""前台删除只软删；物理删除仅 /api/v1/admin。"""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.db.soft_delete import INCLUDE_DELETED
from app.main import app
from app.models.asset import Asset
from app.models.library_asset import LibraryAsset
from app.models.user import User
from app.storage.factory import get_blob_store

PNG = (
    b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR\x00\x00\x00\x01"
    b"\x00\x00\x00\x01\x08\x02\x00\x00\x00\x90wS\xde"
    b"\x00\x00\x00\x0cIDATx\x9cc\xf8\x0f\x00\x00\x01\x01\x00\x05"
    b"\x18\xd8N\x00\x00\x00\x00IEND\xaeB`\x82"
)


def _h(user: str) -> dict[str, str]:
    return {"X-User-Id": user}


def _promote(username: str) -> None:
    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.username == username))
        assert user is not None
        user.is_platform_admin = True
        db.commit()
    finally:
        db.close()


def test_soft_delete_restore_and_admin_hard_delete() -> None:
    owner = f"sd-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        proj = client.post(
            "/api/v1/projects", json={"name": "软删验收"}, headers=_h(owner)
        )
        assert proj.status_code == 201, proj.text
        pid = proj.json()["id"]
        library = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "库"},
            headers=_h(owner),
        ).json()
        up = client.post(
            f"/api/v1/libraries/{library['id']}/assets",
            headers=_h(owner),
            files={"file": ("a.png", PNG, "image/png")},
        )
        assert up.status_code == 201, up.text
        asset_id = up.json()["id"]
        key = up.json()["storage_key"]
        backend = up.json()["storage_backend"]

        denied = client.post(
            "/api/v1/admin/rows/hard-delete",
            json={"table": "assets", "pk": asset_id},
            headers=_h(owner),
        )
        assert denied.status_code == 403, denied.text

        gone = client.delete(f"/api/v1/assets/{asset_id}", headers=_h(owner))
        assert gone.status_code == 204, gone.text
        hidden = client.get(f"/api/v1/assets/{asset_id}", headers=_h(owner))
        assert hidden.status_code == 404
        assert get_blob_store(backend).exists(key)

        _promote(owner)
        restored = client.post(
            "/api/v1/admin/rows/restore",
            json={"table": "assets", "pk": asset_id},
            headers=_h(owner),
        )
        assert restored.status_code == 204, restored.text
        back = client.get(f"/api/v1/assets/{asset_id}", headers=_h(owner))
        assert back.status_code == 200

        blocked = client.post(
            "/api/v1/admin/rows/hard-delete",
            json={"table": "assets", "pk": asset_id},
            headers=_h(owner),
        )
        assert blocked.status_code == 409, blocked.text

        db = SessionLocal()
        try:
            links = list(
                db.scalars(
                    select(LibraryAsset)
                    .where(LibraryAsset.asset_id == asset_id)
                    .execution_options(**INCLUDE_DELETED)
                ).all()
            )
            link_pks = [
                f"{link.library_id}|{link.asset_id}" for link in links
            ]
        finally:
            db.close()
        for pk in link_pks:
            hard_link = client.post(
                "/api/v1/admin/rows/hard-delete",
                json={"table": "library_assets", "pk": pk},
                headers=_h(owner),
            )
            assert hard_link.status_code == 204, hard_link.text

        removed = client.post(
            "/api/v1/admin/rows/hard-delete",
            json={"table": "assets", "pk": asset_id},
            headers=_h(owner),
        )
        assert removed.status_code == 204, removed.text
        missing = client.get(f"/api/v1/assets/{asset_id}", headers=_h(owner))
        assert missing.status_code == 404
        assert not get_blob_store(backend).exists(key)
