"""后台运维：用户禁用/软删、素材检索、模型上传校验。"""

from __future__ import annotations

from io import BytesIO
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


def test_user_disable_blocks_login() -> None:
    admin = f"ops-adm-{uuid4().hex[:8]}"
    victim = f"ops-vic-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        assert (
            client.post(
                "/api/v1/projects", json={"name": "a"}, headers=_h(admin)
            ).status_code
            == 201
        )
        _promote(admin)
        reg = client.post(
            "/api/v1/auth/register",
            json={"username": victim, "password": "secret12"},
        )
        assert reg.status_code == 201, reg.text
        uid = reg.json()["user"]["id"]

        denied = client.post(
            f"/api/v1/admin/users/{uid}/disable",
            headers=_h(victim),
        )
        # victim is not admin
        assert denied.status_code == 403

        ok = client.post(
            f"/api/v1/admin/users/{uid}/disable",
            headers=_h(admin),
        )
        assert ok.status_code == 204, ok.text

        login = client.post(
            "/api/v1/auth/login",
            json={"username": victim, "password": "secret12"},
        )
        assert login.status_code == 403, login.text
        assert "禁用" in login.json().get("detail", "")

        db = SessionLocal()
        try:
            arow = db.scalar(select(User).where(User.username == admin))
            assert arow is not None
            self_r = client.post(
                f"/api/v1/admin/users/{arow.id}/disable",
                headers=_h(admin),
            )
            assert self_r.status_code == 409, self_r.text
        finally:
            db.close()

        en = client.post(
            f"/api/v1/admin/users/{uid}/enable",
            headers=_h(admin),
        )
        assert en.status_code == 204
        login2 = client.post(
            "/api/v1/auth/login",
            json={"username": victim, "password": "secret12"},
        )
        assert login2.status_code == 200, login2.text


def test_user_soft_delete_and_restore() -> None:
    admin = f"ops-sda-{uuid4().hex[:8]}"
    victim = f"ops-sdv-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        client.post("/api/v1/projects", json={"name": "a"}, headers=_h(admin))
        _promote(admin)
        reg = client.post(
            "/api/v1/auth/register",
            json={"username": victim, "password": "secret12"},
        )
        uid = reg.json()["user"]["id"]
        assert (
            client.post(
                f"/api/v1/admin/users/{uid}/soft-delete", headers=_h(admin)
            ).status_code
            == 204
        )
        login = client.post(
            "/api/v1/auth/login",
            json={"username": victim, "password": "secret12"},
        )
        assert login.status_code == 403
        listed = client.get(
            "/api/v1/admin/users?is_deleted=1&limit=40&offset=0",
            headers=_h(admin),
        )
        assert listed.status_code == 200
        assert any(i["id"] == uid for i in listed.json()["items"])
        assert (
            client.post(
                f"/api/v1/admin/users/{uid}/restore", headers=_h(admin)
            ).status_code
            == 204
        )
        login2 = client.post(
            "/api/v1/auth/login",
            json={"username": victim, "password": "secret12"},
        )
        assert login2.status_code == 200, login2.text


def test_admin_assets_search_and_soft_delete() -> None:
    admin = f"ops-as-{uuid4().hex[:8]}"
    png = b"\x89PNG\r\n\x1a\n" + b"\x05" * 48
    with TestClient(app) as client:
        client.post("/api/v1/projects", json={"name": "p"}, headers=_h(admin))
        _promote(admin)
        pid = client.post(
            "/api/v1/projects", json={"name": "p2"}, headers=_h(admin)
        ).json()["id"]
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "L"},
            headers=_h(admin),
        ).json()["id"]
        asset = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h(admin),
            files={"file": ("findme.png", png, "image/png")},
        ).json()["id"]

        page = client.get(
            "/api/v1/admin/assets?q=findme&media_kind=image&is_deleted=0",
            headers=_h(admin),
        )
        assert page.status_code == 200, page.text
        assert any(i["id"] == asset for i in page.json()["items"])

        outsider = f"ops-out-{uuid4().hex[:8]}"
        client.post("/api/v1/projects", json={"name": "x"}, headers=_h(outsider))
        forbid = client.get("/api/v1/admin/assets", headers=_h(outsider))
        assert forbid.status_code == 403

        soft = client.post(
            "/api/v1/admin/assets/soft-delete",
            headers=_h(admin),
            json={"assetId": asset},
        )
        assert soft.status_code == 204, soft.text
        gone = client.get(
            "/api/v1/admin/assets?q=findme&is_deleted=0",
            headers=_h(admin),
        )
        assert all(i["id"] != asset for i in gone.json()["items"])
        deleted = client.get(
            "/api/v1/admin/assets?q=findme&is_deleted=1",
            headers=_h(admin),
        )
        assert any(i["id"] == asset for i in deleted.json()["items"])
        rest = client.post(
            "/api/v1/admin/assets/restore",
            headers=_h(admin),
            json={"assetId": asset},
        )
        assert rest.status_code == 204


def test_assist_upload_rejects_bad_suffix() -> None:
    admin = f"ops-up-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        client.post("/api/v1/projects", json={"name": "p"}, headers=_h(admin))
        _promote(admin)
        bad = client.post(
            "/api/v1/admin/assist-models/upload",
            headers=_h(admin),
            data={
                "slug": f"bad-{uuid4().hex[:6]}",
                "displayName": "Bad",
                "kind": "detect",
            },
            files={"file": ("x.txt", BytesIO(b"hello"), "text/plain")},
        )
        assert bad.status_code == 422, bad.text
