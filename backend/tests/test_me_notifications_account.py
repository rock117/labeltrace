"""站内通知与账户页 API。"""

from __future__ import annotations

from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models.job import Job
from app.models.user import User
from app.services.notifications import notify_job_terminal


def _h(u: str) -> dict[str, str]:
    return {"X-User-Id": u}


def _user_id(username: str) -> str:
    db = SessionLocal()
    try:
        row = db.scalar(select(User).where(User.username == username))
        assert row is not None
        return str(row.id)
    finally:
        db.close()


def test_job_terminal_creates_notification_and_read() -> None:
    user = f"ntf-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        client.post("/api/v1/projects", json={"name": "n"}, headers=_h(user))
        uid = _user_id(user)
        db = SessionLocal()
        try:
            job = Job(
                job_type="echo",
                status="succeeded",
                payload={},
                result={"n": 1},
                created_by=uid,
            )
            db.add(job)
            db.commit()
            db.refresh(job)
            notify_job_terminal(db, job)
            jid = str(job.id)
        finally:
            db.close()

        count = client.get(
            "/api/v1/me/notifications/unread-count", headers=_h(user)
        )
        assert count.status_code == 200
        assert count.json()["count"] >= 1

        listed = client.get(
            "/api/v1/me/notifications?unread=true&limit=40&offset=0",
            headers=_h(user),
        )
        assert listed.status_code == 200
        items = listed.json()["items"]
        assert any(
            (i.get("ref") or {}).get("job_id") == jid for i in items
        )
        nid = next(
            i["id"] for i in items if (i.get("ref") or {}).get("job_id") == jid
        )

        read = client.post(
            f"/api/v1/me/notifications/{nid}/read", headers=_h(user)
        )
        assert read.status_code == 200
        assert read.json()["read_at"] is not None

        count2 = client.get(
            "/api/v1/me/notifications/unread-count", headers=_h(user)
        )
        assert count2.json()["count"] == 0 or all(
            i["id"] != nid
            for i in client.get(
                "/api/v1/me/notifications?unread=true", headers=_h(user)
            ).json()["items"]
        )


def test_account_and_password_change() -> None:
    from app.auth.passwords import hash_password

    user = f"acc-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        client.post("/api/v1/projects", json={"name": "p1"}, headers=_h(user))
        uid = _user_id(user)
        db = SessionLocal()
        try:
            u = db.get(User, UUID(uid))
            assert u is not None
            u.password_hash = hash_password("oldpass1")
            db.commit()
        finally:
            db.close()

        acc = client.get("/api/v1/me/account", headers=_h(user))
        assert acc.status_code == 200, acc.text
        body = acc.json()
        assert body["username"] == user
        assert any(p["name"] == "p1" for p in body["projects"])

        bad = client.post(
            "/api/v1/me/password",
            headers=_h(user),
            json={"current_password": "wrong", "new_password": "newpass1"},
        )
        assert bad.status_code == 403

        ok = client.post(
            "/api/v1/me/password",
            headers=_h(user),
            json={"current_password": "oldpass1", "new_password": "newpass1"},
        )
        assert ok.status_code == 204, ok.text

        login = client.post(
            "/api/v1/auth/login",
            json={"username": user, "password": "newpass1"},
        )
        assert login.status_code == 200, login.text
