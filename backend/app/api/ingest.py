"""服务端硬链接入库 API。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, get_current_user, get_membership
from app.core.errors import ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.db.session import get_db
from app.jobs.service import JobService, get_job_service
from app.models.ingest_run import IngestRun
from app.services.ingest import create_ingest_run

router = APIRouter(tags=["ingest"])
logger = get_logger("labeltrace.api.ingest")


class IngestCreate(BaseModel):
    media_root: str | None = None
    yolo_root: str | None = None
    dataset_name: str | None = None
    dataset_id: UUID | None = None
    profile: str | None = Field(default=None, examples=["detect"])


class IngestOut(BaseModel):
    id: UUID
    project_id: UUID
    dataset_id: UUID | None
    job_id: UUID | None
    media_root: str | None
    yolo_root: str | None
    profile: str | None
    status: str
    stats: dict[str, Any]
    error_message: str | None
    created_by: str
    created_at: datetime

    model_config = {"from_attributes": True}


def _out(row: IngestRun) -> IngestOut:
    return IngestOut.model_validate(row)


@router.post(
    "/projects/{project_id}/ingests",
    response_model=IngestOut,
    status_code=202,
)
def start_ingest(
    project_id: UUID,
    body: IngestCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
) -> IngestOut:
    def enqueue(session: Session, job_type: str, payload: dict, **kwargs: Any) -> Any:
        return jobs.enqueue(session, job_type, payload, **kwargs)

    run = create_ingest_run(
        db,
        project_id=project_id,
        user_id=user.id,
        media_root=body.media_root,
        yolo_root=body.yolo_root,
        dataset_name=body.dataset_name,
        dataset_id=body.dataset_id,
        profile=body.profile,
        enqueue_job=enqueue,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="ingest.start",
        summary=f"启动服务器加载「{body.dataset_name or body.dataset_id or run.id}」",
        project_id=project_id,
        actor_user_id=user.id,
        resource_type="ingest_run",
        resource_id=run.id,
        detail={
            "profile": body.profile,
            "dataset_id": str(run.dataset_id) if run.dataset_id else None,
        },
    )
    return _out(run)


@router.get("/ingests/{ingest_id}", response_model=IngestOut)
def get_ingest(
    ingest_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> IngestOut:
    run = db.get(IngestRun, ingest_id)
    if run is None:
        raise NotFoundError("加载记录不存在")
    m = get_membership(db, run.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return _out(run)


class IngestsPage(BaseModel):
    items: list[IngestOut]
    total: int
    limit: int
    offset: int


@router.get("/projects/{project_id}/ingests", response_model=IngestsPage)
def list_ingests(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    dataset_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> IngestsPage:
    """项目入库记录分页（D14）；取代原先固定 limit 50 且无翻页。"""
    m = get_membership(db, project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    base = select(IngestRun).where(IngestRun.project_id == project_id)
    if dataset_id is not None:
        base = base.where(IngestRun.dataset_id == dataset_id)
    total = int(
        db.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    rows = db.scalars(
        base.order_by(IngestRun.created_at.desc()).offset(offset).limit(limit)
    ).all()
    return IngestsPage(
        items=[_out(r) for r in rows],
        total=total,
        limit=limit,
        offset=offset,
    )
