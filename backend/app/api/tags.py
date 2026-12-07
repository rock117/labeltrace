"""扁平标签 API。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import (
    ALL_ROLES,
    WRITE_ROLES,
    CurrentUser,
    get_current_user,
    get_membership,
    has_any_role,
    require_project_role,
)
from app.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.asset import Asset
from app.models.membership import Membership
from app.models.asset_tag import AssetTag
from app.models.tag import Tag
from app.services.assignment import usernames_for_ids

router = APIRouter(tags=["tags"])
logger = get_logger("labeltrace.api.tags")


class TagCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)


class TagPatch(BaseModel):
    name: str = Field(..., min_length=1, max_length=128)


class TagOut(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    created_by: str | None = None
    created_by_username: str | None = None
    created_at: datetime | None = None
    asset_count: int = 0

    model_config = {"from_attributes": True}


class TagIdsIn(BaseModel):
    tag_ids: list[UUID]


def _tag_out(
    tag: Tag,
    *,
    created_by_username: str | None = None,
    asset_count: int = 0,
) -> TagOut:
    return TagOut(
        id=tag.id,
        project_id=tag.project_id,
        name=tag.name,
        created_by=tag.created_by,
        created_by_username=created_by_username,
        created_at=tag.created_at,
        asset_count=asset_count,
    )


def _asset_counts_by_tag(
    db: Session, project_id: UUID, tag_ids: list[UUID]
) -> dict[UUID, int]:
    if not tag_ids:
        return {}
    rows = db.execute(
        select(AssetTag.tag_id, func.count())
        .join(Asset, Asset.id == AssetTag.asset_id)
        .where(
            AssetTag.tag_id.in_(tag_ids),
            Asset.project_id == project_id,
            Asset.library_visible.is_(True),
        )
        .group_by(AssetTag.tag_id)
    ).all()
    return {tid: int(n) for tid, n in rows}


@router.post("/projects/{project_id}/tags", response_model=TagOut, status_code=201)
def create_tag(
    project_id: UUID,
    body: TagCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> TagOut:
    name = body.name.strip()
    if not name:
        raise ValidationAppError("标签名无效")
    tag = Tag(project_id=project_id, name=name, created_by=user.id)
    db.add(tag)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("标签名称已存在") from None
    db.refresh(tag)
    logger.info("tag_created tag_id=%s name=%s", tag.id, tag.name)
    return _tag_out(
        tag, created_by_username=user.username, asset_count=0
    )


@router.get("/projects/{project_id}/tags", response_model=list[TagOut])
def list_tags(
    project_id: UUID,
    _: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> list[TagOut]:
    rows = list(
        db.scalars(
            select(Tag).where(Tag.project_id == project_id).order_by(Tag.name)
        ).all()
    )
    counts = _asset_counts_by_tag(db, project_id, [t.id for t in rows])
    names = usernames_for_ids(db, [t.created_by for t in rows if t.created_by])
    return [
        _tag_out(
            t,
            created_by_username=(
                names.get(t.created_by) if t.created_by else None
            ),
            asset_count=counts.get(t.id, 0),
        )
        for t in rows
    ]


@router.patch("/projects/{project_id}/tags/{tag_id}", response_model=TagOut)
def patch_tag(
    project_id: UUID,
    tag_id: UUID,
    body: TagPatch,
    _: Annotated[Membership, Depends(require_project_role(*WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> TagOut:
    tag = db.get(Tag, tag_id)
    if tag is None or tag.project_id != project_id:
        raise NotFoundError("标签不存在")
    name = body.name.strip()
    if not name:
        raise ValidationAppError("标签名无效")
    tag.name = name
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("标签名称已存在") from None
    db.refresh(tag)
    logger.info("tag_renamed tag_id=%s name=%s", tag.id, tag.name)
    username = None
    if tag.created_by:
        username = usernames_for_ids(db, [tag.created_by]).get(tag.created_by)
    counts = _asset_counts_by_tag(db, project_id, [tag.id])
    return _tag_out(
        tag,
        created_by_username=username,
        asset_count=counts.get(tag.id, 0),
    )


@router.delete("/projects/{project_id}/tags/{tag_id}", status_code=204)
def delete_tag(
    project_id: UUID,
    tag_id: UUID,
    _: Annotated[Membership, Depends(require_project_role(*WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    tag = db.get(Tag, tag_id)
    if tag is None or tag.project_id != project_id:
        raise NotFoundError("标签不存在")
    db.delete(tag)
    db.commit()
    logger.info("tag_deleted tag_id=%s", tag_id)


@router.put("/assets/{asset_id}/tags", response_model=list[TagOut])
def set_asset_tags(
    asset_id: UUID,
    body: TagIdsIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TagOut]:
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise NotFoundError("素材不存在")
    m = get_membership(db, asset.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    tags = list(
        db.scalars(
            select(Tag).where(
                Tag.project_id == asset.project_id, Tag.id.in_(body.tag_ids)
            )
        ).all()
    )
    if len(tags) != len(set(body.tag_ids)):
        raise ValidationAppError("含非法或不属于本项目的标签")
    existing = db.scalars(
        select(AssetTag).where(AssetTag.asset_id == asset_id)
    ).all()
    for row in existing:
        db.delete(row)
    for t in tags:
        db.add(AssetTag(asset_id=asset_id, tag_id=t.id))
    db.commit()
    names = usernames_for_ids(db, [t.created_by for t in tags if t.created_by])
    return [
        _tag_out(
            t,
            created_by_username=(
                names.get(t.created_by) if t.created_by else None
            ),
        )
        for t in tags
    ]


@router.get("/assets/{asset_id}/tags", response_model=list[TagOut])
def get_asset_tags(
    asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TagOut]:
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise NotFoundError("素材不存在")
    m = get_membership(db, asset.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    tags = list(
        db.scalars(
            select(Tag)
            .join(AssetTag, AssetTag.tag_id == Tag.id)
            .where(AssetTag.asset_id == asset_id)
            .order_by(Tag.name)
        ).all()
    )
    names = usernames_for_ids(db, [t.created_by for t in tags if t.created_by])
    return [
        _tag_out(
            t,
            created_by_username=(
                names.get(t.created_by) if t.created_by else None
            ),
        )
        for t in tags
    ]


class TaggedAssetsPage(BaseModel):
    items: list[dict]
    total: int
    limit: int
    offset: int


@router.get("/projects/{project_id}/assets", response_model=TaggedAssetsPage)
def filter_assets_by_tags(
    project_id: UUID,
    _: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    tag_ids: list[UUID] = Query(default=[]),
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TaggedAssetsPage:
    """库可见素材；多 tag_ids 取交集。分页（D14）。"""
    stmt = select(Asset).where(
        Asset.project_id == project_id,
        Asset.library_visible.is_(True),
        Asset.media_kind.in_(("image", "video")),
    )
    for tid in tag_ids:
        stmt = stmt.where(
            Asset.id.in_(
                select(AssetTag.asset_id).where(AssetTag.tag_id == tid)
            )
        )
    total = int(
        db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    )
    assets = db.scalars(
        stmt.order_by(Asset.created_at.desc()).offset(offset).limit(limit)
    ).all()
    return TaggedAssetsPage(
        items=[
            {
                "id": a.id,
                "filename": a.filename,
                "media_kind": a.media_kind,
                "library_id": a.library_id,
            }
            for a in assets
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
