"""批量解析实体展示名（列表 UI 用；id 仍由调用方保留）。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.project import Project
from app.models.user import User


def project_names(db: Session, ids: set[UUID] | list[UUID]) -> dict[str, str]:
    uniq = {i for i in ids if i is not None}
    if not uniq:
        return {}
    rows = db.execute(
        select(Project.id, Project.name).where(Project.id.in_(uniq))
    ).all()
    return {str(pid): name for pid, name in rows}


def user_usernames(db: Session, ids: set[str] | list[str]) -> dict[str, str]:
    raw = {str(i).strip() for i in ids if i}
    if not raw:
        return {}
    uuids: list[UUID] = []
    for s in raw:
        try:
            uuids.append(UUID(s))
        except ValueError:
            continue
    if not uuids:
        return {}
    rows = db.execute(
        select(User.id, User.username).where(User.id.in_(uuids))
    ).all()
    return {str(uid): name for uid, name in rows}
