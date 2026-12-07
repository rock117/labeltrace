"""注册审核：默认关闭；打开后须超管通过才能登录。"""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient

from app.main import app


def _h(user: str) -> dict[str, str]:
    return {"X-User-Id": user}


def _promote(username: str) -> None:
    from sqlalchemy import select

    from app.db.session import SessionLocal
    from app.models.user import User

    db = SessionLocal()
    try:
        user = db.scalar(select(User).where(User.username == username))
        assert user is not None
        user.is_platform_admin = True
        db.commit()
    finally:
        db.close()


def test_register_without_approval_can_login() -> None:
    name = f"ap-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        created = client.post(
            "/api/v1/auth/register",
            json={"username": name, "password": "secret1"},
        )
        assert created.status_code == 201, created.text
        body = created.json()
        assert body["approval_status"] == "approved"
        assert body["access_token"]
        logged = client.post(
            "/api/v1/auth/login",
            json={"username": name, "password": "secret1"},
        )
        assert logged.status_code == 200, logged.text


def test_approval_required_until_admin_passes() -> None:
    admin = f"ap-admin-{uuid4().hex[:8]}"
    newbie = f"ap-new-{uuid4().hex[:8]}"
    outsider = f"ap-out-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        made = client.post(
            "/api/v1/projects",
            json={"name": "审核"},
            headers=_h(admin),
        )
        assert made.status_code == 201, made.text
        _promote(admin)
        client.post("/api/v1/projects", json={"name": "旁人"}, headers=_h(outsider))

        denied = client.put(
            "/api/v1/admin/settings",
            json={"registration_requires_approval": True},
            headers=_h(outsider),
        )
        assert denied.status_code == 403, denied.text

        try:
            turned = client.put(
                "/api/v1/admin/settings",
                json={"registration_requires_approval": True},
                headers=_h(admin),
            )
            assert turned.status_code == 200, turned.text
            assert turned.json()["registration_requires_approval"] is True

            policy = client.get("/api/v1/auth/registration-policy")
            assert policy.status_code == 200
            assert policy.json()["registration_requires_approval"] is True

            created = client.post(
                "/api/v1/auth/register",
                json={"username": newbie, "password": "secret1"},
            )
            assert created.status_code == 201, created.text
            body = created.json()
            assert body["approval_status"] == "pending"
            assert not body.get("access_token")
            user_id = body["user"]["id"]

            blocked = client.post(
                "/api/v1/auth/login",
                json={"username": newbie, "password": "secret1"},
            )
            assert blocked.status_code == 403, blocked.text

            queued = client.get(
                "/api/v1/admin/users?approval_status=pending&limit=40&offset=0",
                headers=_h(admin),
            )
            assert queued.status_code == 200, queued.text
            assert any(row["id"] == user_id for row in queued.json()["items"])

            outsider_approve = client.post(
                f"/api/v1/admin/users/{user_id}/approve",
                headers=_h(outsider),
            )
            assert outsider_approve.status_code == 403, outsider_approve.text

            approved = client.post(
                f"/api/v1/admin/users/{user_id}/approve",
                headers=_h(admin),
            )
            assert approved.status_code == 204, approved.text
            logged = client.post(
                "/api/v1/auth/login",
                json={"username": newbie, "password": "secret1"},
            )
            assert logged.status_code == 200, logged.text

            rejected = client.post(
                f"/api/v1/admin/users/{user_id}/reject",
                headers=_h(admin),
            )
            assert rejected.status_code == 204, rejected.text
            again = client.post(
                "/api/v1/auth/login",
                json={"username": newbie, "password": "secret1"},
            )
            assert again.status_code == 403, again.text

            me = client.get("/api/v1/auth/me", headers=_h(admin))
            assert me.status_code == 200, me.text
            lockout = client.post(
                f"/api/v1/admin/users/{me.json()['id']}/reject",
                headers=_h(admin),
            )
            assert lockout.status_code == 409, lockout.text
        finally:
            off = client.put(
                "/api/v1/admin/settings",
                json={"registration_requires_approval": False},
                headers=_h(admin),
            )
            assert off.status_code == 200, off.text
