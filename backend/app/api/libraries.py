"""素材库树 CRUD。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import (
    ALL_ROLES,
    WRITE_ROLES,
    CurrentUser,
    get_current_user,
    require_project_role,
)
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.asset import Asset
from app.models.library import Library
from app.models.library_asset import LibraryAsset
from app.models.membership import Membership
from app.services.assignment import usernames_for_ids
from app.services.libraries import delete_library

router = APIRouter(tags=["libraries"])
logger = get_logger("labeltrace.libraries")


class LibraryCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    parent_id: UUID | None = None


class LibraryOut(BaseModel):
    id: UUID
    project_id: UUID
    parent_id: UUID | None
    name: str
    path: str
    created_at: datetime | None = None
    created_by: str | None = None
    created_by_username: str | None = None
    # 该素材库内直接存放的库可见视频 / 图片数（不含子孙、不含 frame）
    video_count: int = 0
    image_count: int = 0
    # 直接子素材库数量（不含更深子孙）
    child_count: int = 0

    model_config = {"from_attributes": True}


class LibraryPage(BaseModel):
    items: list[LibraryOut]
    total: int
    limit: int
    offset: int


def _direct_media_counts(
    db: Session, library_ids: list[UUID]
) -> dict[UUID, tuple[int, int]]:
    counts = {lid: (0, 0) for lid in library_ids}
    if not library_ids:
        return counts
    rows = db.execute(
        select(LibraryAsset.library_id, Asset.media_kind, func.count())
        .join(Asset, Asset.id == LibraryAsset.asset_id)
        .where(
            LibraryAsset.library_id.in_(library_ids),
            Asset.library_visible.is_(True),
            Asset.media_kind.in_(("image", "video")),
        )
        .group_by(LibraryAsset.library_id, Asset.media_kind)
    ).all()
    video: dict[UUID, int] = {}
    image: dict[UUID, int] = {}
    for library_id, kind, n in rows:
        if kind == "video":
            video[library_id] = int(n)
        elif kind == "image":
            image[library_id] = int(n)
    return {lid: (video.get(lid, 0), image.get(lid, 0)) for lid in library_ids}


def _direct_child_counts(
    db: Session, library_ids: list[UUID]
) -> dict[UUID, int]:
    counts = {lid: 0 for lid in library_ids}
    if not library_ids:
        return counts
    rows = db.execute(
        select(Library.parent_id, func.count())
        .where(Library.parent_id.in_(library_ids))
        .group_by(Library.parent_id)
    ).all()
    for parent_id, n in rows:
        if parent_id is not None:
            counts[parent_id] = int(n)
    return counts


def _libraries_out(db: Session, libraries: list[Library]) -> list[LibraryOut]:
    if not libraries:
        return []
    ids = [lib.id for lib in libraries]
    media = _direct_media_counts(db, ids)
    children = _direct_child_counts(db, ids)
    names = usernames_for_ids(
        db, [lib.created_by for lib in libraries if lib.created_by]
    )
    return [
        LibraryOut(
            id=lib.id,
            project_id=lib.project_id,
            parent_id=lib.parent_id,
            name=lib.name,
            path=lib.path,
            created_at=lib.created_at,
            created_by=lib.created_by,
            created_by_username=(
                names.get(lib.created_by) if lib.created_by else None
            ),
            video_count=media[lib.id][0],
            image_count=media[lib.id][1],
            child_count=children[lib.id],
        )
        for lib in libraries
    ]


def _build_path(parent: Library | None, name: str) -> str:
    if parent is None:
        return name
    return f"{parent.path}/{name}"


@router.post(
    "/projects/{project_id}/libraries",
    response_model=LibraryOut,
    status_code=201,
)
def create_library(
    project_id: UUID,
    body: LibraryCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> LibraryOut:
    name = body.name.strip()
    if not name:
        raise ConflictError("素材库名无效", code="invalid_library_name")

    parent: Library | None = None
    if body.parent_id is not None:
        parent = db.get(Library, body.parent_id)
        if parent is None or parent.project_id != project_id:
            raise NotFoundError("父素材库不存在")

    library = Library(
        project_id=project_id,
        parent_id=body.parent_id,
        name=name,
        path=_build_path(parent, name),
        created_by=user.id,
    )
    db.add(library)
    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        logger.warning(
            "library_name_conflict project_id=%s parent_id=%s name=%s",
            project_id,
            body.parent_id,
            name,
        )
        raise ConflictError("同级素材库名称已存在") from None
    db.refresh(library)
    logger.info(
        "library_created library_id=%s path=%s",
        library.id,
        library.path,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="library.create",
        summary=f"创建素材库「{library.name}」",
        project_id=project_id,
        actor_user_id=user.id,
        resource_type="library",
        resource_id=library.id,
        detail={"name": library.name, "path": library.path},
    )
    return _libraries_out(db, [library])[0]


@router.get("/projects/{project_id}/libraries")
def list_libraries(
    project_id: UUID,
    _: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    parent_id: UUID | None = Query(default=None),
    flat: Annotated[
        bool,
        Query(
            description=(
                "True 时打平分页列出子树：parent_id 为空=项目顶层下全部；"
                "有 parent_id=该库路径下的子孙（不含自身）"
            ),
        ),
    ] = False,
    q: Annotated[
        str | None,
        Query(description="仅 flat=true：按名称或 path 模糊筛选（大小写不敏感）"),
    ] = None,
    sort: Annotated[
        Literal[
            "created_at_asc",
            "created_at_desc",
            "name_asc",
            "name_desc",
            "path_asc",
            "path_desc",
        ],
        Query(description="仅 flat=true：按创建时间 / 名称 / 路径排序"),
    ] = "created_at_desc",
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> list[LibraryOut] | LibraryPage:
    stmt = select(Library).where(Library.project_id == project_id)
    if flat:
        if parent_id is not None:
            parent = db.get(Library, parent_id)
            if parent is None or parent.project_id != project_id:
                raise NotFoundError("素材库不存在")
            # 仅当前目录子孙（path 前缀）；不含自身、不含兄弟树
            stmt = stmt.where(Library.path.startswith(f"{parent.path}/"))
        term = (q or "").strip()
        if term:
            pattern = f"%{term}%"
            stmt = stmt.where(
                or_(Library.name.ilike(pattern), Library.path.ilike(pattern))
            )
        total = int(
            db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
        )
        if sort == "name_asc":
            order_by = (Library.name.asc(), Library.path.asc())
        elif sort == "name_desc":
            order_by = (Library.name.desc(), Library.path.asc())
        elif sort == "path_asc":
            order_by = (Library.path.asc(), Library.name.asc())
        elif sort == "path_desc":
            order_by = (Library.path.desc(), Library.name.asc())
        elif sort == "created_at_asc":
            order_by = (
                Library.created_at.asc().nulls_last(),
                Library.path.asc(),
                Library.name.asc(),
            )
        else:
            order_by = (
                Library.created_at.desc().nulls_last(),
                Library.path.asc(),
                Library.name.asc(),
            )
        stmt = stmt.order_by(*order_by).offset(offset).limit(limit)
        libraries = list(db.scalars(stmt).all())
        return LibraryPage(
            items=_libraries_out(db, libraries),
            total=total,
            limit=limit,
            offset=offset,
        )

    if parent_id is None:
        stmt = stmt.where(Library.parent_id.is_(None))
    else:
        stmt = stmt.where(Library.parent_id == parent_id)
    stmt = stmt.order_by(Library.created_at.desc(), Library.name)
    libraries = list(db.scalars(stmt).all())
    return _libraries_out(db, libraries)


@router.get("/libraries/{library_id}", response_model=LibraryOut)
def get_library(
    library_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> LibraryOut:
    library = db.get(Library, library_id)
    if library is None:
        raise NotFoundError("素材库不存在")
    from app.auth.deps import get_membership

    m = get_membership(db, library.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return _libraries_out(db, [library])[0]


class LibraryRename(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)


@router.patch("/libraries/{library_id}", response_model=LibraryOut)
def rename_library(
    library_id: UUID,
    body: LibraryRename,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> LibraryOut:
    from app.auth.deps import WRITE_ROLES, get_membership, has_any_role

    library = db.get(Library, library_id)
    if library is None:
        raise NotFoundError("素材库不存在")
    m = get_membership(db, library.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")

    name = body.name.strip()
    if not name:
        raise ConflictError("素材库名无效", code="invalid_library_name")

    parent: Library | None = None
    if library.parent_id is not None:
        parent = db.get(Library, library.parent_id)

    old_path = library.path
    new_path = _build_path(parent, name)
    library.name = name
    library.path = new_path

    descendants = list(
        db.scalars(
            select(Library).where(
                Library.project_id == library.project_id,
                Library.path.like(f"{old_path}/%"),
            )
        ).all()
    )
    for child in descendants:
        child.path = new_path + child.path[len(old_path) :]

    try:
        db.commit()
    except IntegrityError:
        db.rollback()
        raise ConflictError("同级素材库名称已存在") from None
    db.refresh(library)
    logger.info(
        "library_renamed library_id=%s old_path=%s new_path=%s",
        library_id,
        old_path,
        new_path,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="library.rename",
        summary=f"重命名素材库为「{library.name}」",
        project_id=library.project_id,
        actor_user_id=user.id,
        resource_type="library",
        resource_id=library.id,
        detail={"old_path": old_path, "new_path": new_path},
    )
    return _libraries_out(db, [library])[0]


class LibraryDeleteOut(BaseModel):
    deleted_libraries: int
    deleted_assets: int
    blob_errors: int = 0


@router.delete("/libraries/{library_id}", response_model=LibraryDeleteOut)
def delete_library_api(
    library_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> LibraryDeleteOut:
    """删除素材库及子孙与其中未引用的库可见素材；硬链只摘 Blob，不碰源文件。"""
    library = db.get(Library, library_id)
    project_id = library.project_id if library else None
    lib_name = library.name if library else str(library_id)
    result = delete_library(db, library_id=library_id, user_id=user.id)
    from app.services.system_events import record_audit

    record_audit(
        action="library.delete",
        summary=f"删除素材库「{lib_name}」",
        project_id=project_id,
        actor_user_id=user.id,
        resource_type="library",
        resource_id=library_id,
        detail=result,
    )
    return LibraryDeleteOut(**result)
