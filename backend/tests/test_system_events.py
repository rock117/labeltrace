"""系统事件：audit 写入、500/error、列表筛选分页、非超管 403。"""

from __future__ import annotations

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.main import app
from app.models.system_event import SystemEvent
from app.models.user import User
from app.services.system_events import record_audit, record_error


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


def _user_id(username: str) -> str:
    db = SessionLocal()
    try:
        row = db.scalar(select(User).where(User.username == username))
        assert row is not None
        return str(row.id)
    finally:
        db.close()


def test_record_audit_and_list_requires_admin() -> None:
    user = f"se-u-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        r = client.post(
            "/api/v1/projects", json={"name": f"se-p-{uuid4().hex[:6]}"}, headers=_h(user)
        )
        assert r.status_code == 201, r.text
        project_id = r.json()["id"]

        # 创建数据集 → audit
        ds = client.post(
            f"/api/v1/projects/{project_id}/datasets",
            json={"name": "审计集"},
            headers=_h(user),
        )
        assert ds.status_code == 201, ds.text

        db = SessionLocal()
        try:
            row = db.scalar(
                select(SystemEvent)
                .where(SystemEvent.action == "dataset.create")
                .order_by(SystemEvent.occurred_at.desc())
            )
            assert row is not None
            assert row.kind == "audit"
            assert "审计集" in row.summary
            assert str(row.project_id) == project_id
        finally:
            db.close()

        denied = client.get("/api/v1/admin/system-events", headers=_h(user))
        assert denied.status_code == 403

        _promote(user)
        ok = client.get(
            "/api/v1/admin/system-events",
            params={"kind": "audit", "action": "dataset.create", "limit": 20},
            headers=_h(user),
        )
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["total"] >= 1
        assert body["limit"] == 20
        assert "offset" in body
        assert any("审计集" in (it.get("summary") or "") for it in body["items"])


def test_record_error_http_500() -> None:
    """直接调用 record_error 模拟 500 落库；列表可筛。"""
    rid = f"req-{uuid4().hex[:10]}"
    record_error(
        action="http.500",
        summary="测试未处理异常 GET /api/v1/__probe",
        request_id=rid,
        http_method="GET",
        http_path="/api/v1/__probe",
        http_status=500,
        detail={"type": "RuntimeError", "message": "boom"},
    )
    admin = f"se-admin-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        client.post("/api/v1/projects", json={"name": "x"}, headers=_h(admin))
        _promote(admin)
        r = client.get(
            "/api/v1/admin/system-events",
            params={"kind": "error", "request_id": rid},
            headers=_h(admin),
        )
        assert r.status_code == 200, r.text
        items = r.json()["items"]
        assert len(items) >= 1
        assert items[0]["http_status"] == 500
        assert items[0]["request_id"] == rid


def test_hard_delete_and_filter_by_project_name() -> None:
    admin = f"se-del-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        pr = client.post(
            "/api/v1/projects",
            json={"name": f"可删项目-{uuid4().hex[:5]}"},
            headers=_h(admin),
        )
        assert pr.status_code == 201, pr.text
        project_id = pr.json()["id"]
        pname = pr.json()["name"]
        client.post(
            f"/api/v1/projects/{project_id}/datasets",
            json={"name": "待删审计"},
            headers=_h(admin),
        )
        _promote(admin)

        listed = client.get(
            "/api/v1/admin/system-events",
            params={"project": pname[:4], "action": "dataset.create"},
            headers=_h(admin),
        )
        assert listed.status_code == 200, listed.text
        items = [
            it
            for it in listed.json()["items"]
            if it.get("project_id") == project_id
        ]
        assert items, listed.text
        eid = items[0]["id"]

        gone = client.delete(
            f"/api/v1/admin/system-events/{eid}", headers=_h(admin)
        )
        assert gone.status_code == 204, gone.text
        db = SessionLocal()
        try:
            assert db.get(SystemEvent, eid) is None
        finally:
            db.close()


def test_record_audit_helper_scrubs_secrets() -> None:
    record_audit(
        action="test.scrub",
        summary="scrub 测试",
        detail={"password": "secret", "token": "abc", "ok": 1},
    )
    db = SessionLocal()
    try:
        row = db.scalar(
            select(SystemEvent)
            .where(SystemEvent.action == "test.scrub")
            .order_by(SystemEvent.occurred_at.desc())
        )
        assert row is not None
        assert row.detail.get("password") == "[redacted]"
        assert row.detail.get("token") == "[redacted]"
        assert row.detail.get("ok") == 1
    finally:
        db.close()
