"""工作区项目任务：列表权限、取消 pending、重试。"""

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
    project_id: str,
    created_by: str,
    status: str = "pending",
    job_type: str = "echo",
    payload: dict | None = None,
    error_message: str | None = None,
) -> str:
    db = SessionLocal()
    try:
        row = Job(
            job_type=job_type,
            status=status,
            payload=payload or {"n": 1},
            project_id=UUID(project_id),
            created_by=created_by,
            error_message=error_message,
        )
        db.add(row)
        db.commit()
        db.refresh(row)
        return str(row.id)
    finally:
        db.close()


def test_project_jobs_list_member_and_non_member() -> None:
    owner = f"pj-own-{uuid4().hex[:8]}"
    stranger = f"pj-str-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "jobs-list"}, headers=_h(owner)
        ).json()["id"]
        client.post("/api/v1/projects", json={"name": "x"}, headers=_h(stranger))
        jid = _insert_job(project_id=pid, created_by=_user_id(owner))

        ok = client.get(f"/api/v1/projects/{pid}/jobs", headers=_h(owner))
        assert ok.status_code == 200, ok.text
        body = ok.json()
        assert body["total"] >= 1
        assert any(i["id"] == jid for i in body["items"])
        assert "limit" in body and "offset" in body

        denied = client.get(f"/api/v1/projects/{pid}/jobs", headers=_h(stranger))
        assert denied.status_code == 403


def test_cancel_pending_and_annotator_cannot_cancel_others() -> None:
    owner = f"pj-co-{uuid4().hex[:8]}"
    ann = f"pj-ca-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "jobs-cancel"}, headers=_h(owner)
        ).json()["id"]
        client.post(
            f"/api/v1/projects/{pid}/members",
            json={"user_id": ann, "roles": ["annotator"]},
            headers=_h(owner),
        )
        oid = _user_id(owner)
        aid = _user_id(ann)

        reset_job_backend()
        noop = JobService(backend=_NoopBackend())
        app.dependency_overrides[get_job_service] = lambda: noop
        owner_jid = _insert_job(project_id=pid, created_by=oid, payload={"n": 99})
        ann_jid = _insert_job(project_id=pid, created_by=aid, payload={"n": 2})
        try:
            forbidden = client.post(
                f"/api/v1/projects/{pid}/jobs/{owner_jid}/cancel",
                headers=_h(ann),
            )
            assert forbidden.status_code == 403, forbidden.text

            owner_cancel = client.post(
                f"/api/v1/projects/{pid}/jobs/{owner_jid}/cancel",
                headers=_h(owner),
            )
            assert owner_cancel.status_code == 200, owner_cancel.text
            assert owner_cancel.json()["status"] == "cancelled"

            ok = client.post(
                f"/api/v1/projects/{pid}/jobs/{ann_jid}/cancel",
                headers=_h(ann),
            )
            assert ok.status_code == 200, ok.text
            assert ok.json()["status"] == "cancelled"
        finally:
            app.dependency_overrides.pop(get_job_service, None)
            reset_job_backend()


def test_retry_creates_new_job() -> None:
    owner = f"pj-rt-{uuid4().hex[:8]}"
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "jobs-retry"}, headers=_h(owner)
        ).json()["id"]
        oid = _user_id(owner)

        reset_job_backend()
        noop = JobService(backend=_NoopBackend())
        app.dependency_overrides[get_job_service] = lambda: noop
        old_id = _insert_job(
            project_id=pid,
            created_by=oid,
            status="failed",
            payload={"n": 7},
            error_message="boom",
        )
        try:
            resp = client.post(
                f"/api/v1/projects/{pid}/jobs/{old_id}/retry",
                headers=_h(owner),
            )
            assert resp.status_code == 201, resp.text
            new_body = resp.json()
            assert new_body["id"] != old_id
            assert new_body["status"] == "pending"
            assert new_body["job_type"] == "echo"
            assert new_body["project_id"] == pid

            detail = client.get(
                f"/api/v1/projects/{pid}/jobs/{old_id}",
                headers=_h(owner),
            )
            assert detail.status_code == 200
            assert detail.json()["status"] == "failed"
        finally:
            app.dependency_overrides.pop(get_job_service, None)
            reset_job_backend()
