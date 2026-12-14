"""项目待办（派生）API。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy.orm import Session

from app.auth.deps import ALL_ROLES, CurrentUser, get_current_user, require_project_role
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.membership import Membership
from app.services.project_todos import list_project_todos

router = APIRouter(tags=["project-todos"])
logger = get_logger("labeltrace.api.project_todos")


class ProjectTodoOut(BaseModel):
    kind: Literal["annotate_mine", "reject_mine", "review"]
    summary: str
    count: int
    dataset_id: UUID
    dataset_name: str
    href: str
    arrived_at: datetime | None = Field(
        None,
        description=(
            "进入当前待办态的最近时间："
            "annotate_mine=assigned_at（无则草稿 created_at）；"
            "reject_mine=rejected_at；review=交审 updated_at"
        ),
    )
    from_kind: Literal["assign", "reject", "submit"] | None = Field(
        None,
        description="来源动作：assign=指派；reject=驳回；submit=交审",
    )
    from_user_id: str | None = None
    from_username: str | None = Field(
        None, description="来源人用户名（指派/驳回/交审）"
    )


class ProjectTodosPage(BaseModel):
    items: list[ProjectTodoOut]
    total: int
    limit: int
    offset: int


@router.get(
    "/projects/{project_id}/todos",
    response_model=ProjectTodosPage,
)
def get_project_todos(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    m: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    kind: Annotated[
        Literal["annotate_mine", "reject_mine", "review"] | None,
        Query(),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 40,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> ProjectTodosPage:
    """与我相关的人工待办（标注 / 驳回 / 审核）；不含后台 Job。"""
    all_items = list_project_todos(
        db,
        project_id=project_id,
        membership=m,
        user_id=user.id,
        kind=kind,  # type: ignore[arg-type]
    )
    total = len(all_items)
    page = all_items[offset : offset + limit]
    logger.info(
        "project_todos project_id=%s user=%s total=%s kind=%s",
        project_id,
        user.id,
        total,
        kind or "all",
    )
    return ProjectTodosPage(
        items=[
            ProjectTodoOut(
                kind=it.kind,
                summary=it.summary,
                count=it.count,
                dataset_id=it.dataset_id,
                dataset_name=it.dataset_name,
                href=it.href,
                arrived_at=it.arrived_at,
                from_kind=it.from_kind,
                from_user_id=it.from_user_id,
                from_username=it.from_username,
            )
            for it in page
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
