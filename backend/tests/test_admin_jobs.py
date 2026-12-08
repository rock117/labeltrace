"""超管全站任务：列表 403、取消、重试无归属。"""

from __future__ import annotations

from typing import Any
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.db.session import SessionLocal
from app.jobs.base import JobBackend
from app.jobs.service import JobService, get_job_service, reset_job_backend
from app.main import app
from app.models.job import Job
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


def _user_id(username: str) -> str:
    db = SessionLocal()
    try:
        row = db.scalar(select(User).where(User.username == username))
        assert row is not None
        return str(row.id)
    finally:
        db.close()


class _NoopBackend(JobBackend):
    backend_id = "noop"

    def enqueue(self, job_id: UUID, job_type: str, payload: dict[str, Any]) -> None:
        return None


def _insert_job(
    *,
    created_by: str | None,
    status: str = "pending",
    project_id: str | None = None,
    payload: dict | None = None,
    error_message: str | None = None,
) -> str:
    db = SessionLocal()
    try:
        row = Job(
            job_type="echo",
            status=status,
            payload=payload or {"n": 1},
            project_id=UUID(project_id) if project_id else None,
            created_by=created_by,
            error_message=error_message,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return str(row.id)
    finally:
        db.close()


def test_admin_jobs_requires_platform_admin() -> None:
    user = f"aj-u-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        client.post("/api/v1/projects", json={"name": "x"}, headers=_h(user))
        denied = client.get("/api/v1/admin/jobs", headers=_h(user))
        assert denied.status_code == 403


def test_admin_list_cancel_retry_orphan() -> None:
    admin = f"aj-adm-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        client.post("/api/v1/projects", json={"name": "a"}, headers=_h(admin))
        _promote(admin)
        aid = _user_id(admin)

        reset_job_backend()
        noop = JobService(backend=_NoopBackend())
        app.dependency_overrides[get_job_service] = lambda: noop
        try:
            orphan_id = _insert_job(created_by=aid, project_id=None, status="pending")
            failed_id = _insert_job(
                created_by=aid,
                project_id=None,
                status="failed",
                error_message="x",
            )

            listed = client.get(
                "/api/v1/admin/jobs?orphan_only=true&limit=40&offset=0",
                headers=_h(admin),
            )
            assert listed.status_code == 200, listed.text
            body = listed.json()
            assert body["total"] >= 2
            ids = {i["id"] for i in body["items"]}
            assert orphan_id in ids and failed_id in ids
            hit = next(i for i in body["items"] if i["id"] == orphan_id)
            assert hit.get("created_by_username") == admin
            assert hit.get("project_name") is None

            cancel = client.post(
                f"/api/v1/admin/jobs/{orphan_id}/cancel",
                headers=_h(admin),
            )
            assert cancel.status_code == 200, cancel.text
            assert cancel.json()["status"] == "cancelled"

            retry = client.post(
                f"/api/v1/admin/jobs/{failed_id}/retry",
                headers=_h(admin),
            )
            assert retry.status_code == 201, retry.text
            new_body = retry.json()
            assert new_body["id"] != failed_id
            assert new_body["status"] == "pending"
            assert new_body["project_id"] is None

            old = client.get(
                f"/api/v1/admin/jobs/{failed_id}",
                headers=_h(admin),
            )
            assert old.json()["status"] == "failed"
        finally:
            app.dependency_overrides.pop(get_job_service, None)
            reset_job_backend()
