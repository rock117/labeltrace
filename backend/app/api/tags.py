"""扁平标签 API。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import (
    ALL_ROLES,
    OWNER_ROLES,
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
from app.models.asset_tag import AssetTag
from app.models.dataset import Dataset
from app.models.dataset_tag import DatasetTag
from app.models.library import Library
from app.models.membership import Membership
from app.models.ml_model import MlModel
from app.models.ml_model_tag import MlModelTag
from app.models.tag import Tag
from app.services.assignment import usernames_for_ids
from app.services.project_tags import delete_project_tag, replace_tags
from app.services.system_events import record_audit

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
    dataset_count: int = 0
    model_count: int = 0

    model_config = {"from_attributes": True}


class TagIdsIn(BaseModel):
    tag_ids: list[UUID]


def _tag_out(
    tag: Tag,
    *,
    created_by_username: str | None = None,
    asset_count: int = 0,
    dataset_count: int = 0,
    model_count: int = 0,
) -> TagOut:
    return TagOut(
        id=tag.id,
        project_id=tag.project_id,
        name=tag.name,
        created_by=tag.created_by,
        created_by_username=created_by_username,
        created_at=tag.created_at,
        asset_count=asset_count,
        dataset_count=dataset_count,
        model_count=model_count,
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


def _dataset_counts_by_tag(
    db: Session, project_id: UUID, tag_ids: list[UUID]
) -> dict[UUID, int]:
    if not tag_ids:
        return {}
    rows = db.execute(
        select(DatasetTag.tag_id, func.count())
        .join(Dataset, Dataset.id == DatasetTag.dataset_id)
        .where(DatasetTag.tag_id.in_(tag_ids), Dataset.project_id == project_id)
        .group_by(DatasetTag.tag_id)
    )
    return {tid: int(n) for tid, n in rows}


def _model_counts_by_tag(
    db: Session, project_id: UUID, tag_ids: list[UUID]
) -> dict[UUID, int]:
    if not tag_ids:
        return {}
    rows = db.execute(
        select(MlModelTag.tag_id, func.count())
        .join(MlModel, MlModel.id == MlModelTag.model_id)
        .where(MlModelTag.tag_id.in_(tag_ids), MlModel.project_id == project_id)
        .group_by(MlModelTag.tag_id)
    )
    return {tid: int(n) for tid, n in rows}


def _audit_tag(user: CurrentUser, tag: Tag, action: str, text: str) -> None:
    record_audit(
        action=action,
        summary=f"{user.username} 在项目 {str(tag.project_id)[:8]} {text}标签「{tag.name}」",
        project_id=tag.project_id,
        actor_user_id=user.id,
        resource_type="tag",
        resource_id=tag.id,
    )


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
    _audit_tag(user, tag, "tag.create", "创建")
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
    ids = [t.id for t in rows]
    counts = _asset_counts_by_tag(db, project_id, ids)
    dataset_counts = _dataset_counts_by_tag(db, project_id, ids)
    model_counts = _model_counts_by_tag(db, project_id, ids)
    names = usernames_for_ids(db, [t.created_by for t in rows if t.created_by])
    return [
        _tag_out(
            t,
            created_by_username=(
                names.get(t.created_by) if t.created_by else None
            ),
            asset_count=counts.get(t.id, 0),
            dataset_count=dataset_counts.get(t.id, 0),
            model_count=model_counts.get(t.id, 0),
        )
        for t in rows
    ]


@router.patch("/projects/{project_id}/tags/{tag_id}", response_model=TagOut)
def patch_tag(
    project_id: UUID,
    tag_id: UUID,
    body: TagPatch,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> TagOut:
    tag = db.get(Tag, tag_id, with_for_update=True)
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
    _audit_tag(user, tag, "tag.rename", "重命名")
    username = None
    if tag.created_by:
        username = usernames_for_ids(db, [tag.created_by]).get(tag.created_by)
    counts = _asset_counts_by_tag(db, project_id, [tag.id])
    return _tag_out(
        tag,
        created_by_username=username,
        asset_count=counts.get(tag.id, 0),
        dataset_count=_dataset_counts_by_tag(db, project_id, [tag.id]).get(tag.id, 0),
        model_count=_model_counts_by_tag(db, project_id, [tag.id]).get(tag.id, 0),
    )


@router.delete("/projects/{project_id}/tags/{tag_id}", status_code=204)
def delete_tag(
    project_id: UUID,
    tag_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    tag = db.get(Tag, tag_id, with_for_update=True)
    if tag is None or tag.project_id != project_id:
        raise NotFoundError("标签不存在")
    delete_project_tag(db, tag, user.id)
    db.commit()
    logger.info("tag_soft_deleted tag_id=%s", tag_id)
    _audit_tag(user, tag, "tag.delete", "删除")


@router.put("/assets/{asset_id}/tags", response_model=list[TagOut])
def set_asset_tags(
    asset_id: UUID,
    body: TagIdsIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TagOut]:
    asset = db.get(Asset, asset_id, with_for_update=True)
    if asset is None:
        raise NotFoundError("素材不存在")
    return _set_tags(db, asset, body, user)


@router.put("/datasets/{dataset_id}/tags", response_model=list[TagOut])
def set_dataset_tags(
    dataset_id: UUID,
    body: TagIdsIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TagOut]:
    dataset = db.get(Dataset, dataset_id, with_for_update=True)
    if dataset is None:
        raise NotFoundError("数据集不存在")
    return _set_tags(db, dataset, body, user)


@router.put("/models/{model_id}/tags", response_model=list[TagOut])
def set_model_tags(
    model_id: UUID,
    body: TagIdsIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TagOut]:
    model = db.get(MlModel, model_id, with_for_update=True)
    if model is None:
        raise NotFoundError("模型不存在")
    return _set_tags(db, model, body, user)


def _set_tags(
    db: Session, target: Dataset | Asset | MlModel, body: TagIdsIn, user: CurrentUser
) -> list[TagOut]:
    m = get_membership(db, target.project_id, user.id)
    write_roles = OWNER_ROLES if isinstance(target, MlModel) else WRITE_ROLES
    if m is None or not has_any_role(m, write_roles):
        raise ForbiddenError("权限不足")
    tags = replace_tags(db, target, body.tag_ids, user.id)
    result = _linked_tags_out(db, tags)
    project_id, target_id = target.project_id, target.id
    if isinstance(target, Dataset):
        kind, name = "dataset", f"数据集「{target.name}」"
    elif isinstance(target, MlModel):
        kind, name = "model", f"模型「{target.name}」"
    else:
        kind, name = "asset", f"素材「{target.filename}」"
    db.commit()
    record_audit(
        action=f"{kind}.tags.update",
        summary=f"{user.username} 更新{name}的标签（{len(result)} 个）",
        project_id=project_id,
        actor_user_id=user.id,
        resource_type=kind,
        resource_id=target_id,
        detail={"tag_ids": [str(t.id) for t in result]},
    )
    return result


@router.get("/datasets/{dataset_id}/tags", response_model=list[TagOut])
def get_dataset_tags(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TagOut]:
    dataset = db.get(Dataset, dataset_id)
    if dataset is None:
        raise NotFoundError("数据集不存在")
    if get_membership(db, dataset.project_id, user.id) is None:
        raise ForbiddenError("不是项目成员")
    tags = db.scalars(
        select(Tag)
        .join(DatasetTag, DatasetTag.tag_id == Tag.id)
        .where(DatasetTag.dataset_id == dataset_id, Tag.project_id == dataset.project_id)
        .order_by(Tag.name)
    )
    return _linked_tags_out(db, list(tags))


@router.get("/models/{model_id}/tags", response_model=list[TagOut])
def get_model_tags(
    model_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[TagOut]:
    model = db.get(MlModel, model_id)
    if model is None:
        raise NotFoundError("模型不存在")
    if get_membership(db, model.project_id, user.id) is None:
        raise ForbiddenError("不是项目成员")
    tags = db.scalars(
        select(Tag)
        .join(MlModelTag, MlModelTag.tag_id == Tag.id)
        .where(MlModelTag.model_id == model_id, Tag.project_id == model.project_id)
        .order_by(Tag.name)
    )
    return _linked_tags_out(db, list(tags))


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
            .where(AssetTag.asset_id == asset_id, Tag.project_id == asset.project_id)
            .order_by(Tag.name)
        ).all()
    )
    return _linked_tags_out(db, tags)


def _linked_tags_out(db: Session, tags: list[Tag]) -> list[TagOut]:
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


class AssetTagBrief(BaseModel):
    id: UUID
    name: str


class ProjectAssetOut(BaseModel):
    id: UUID
    filename: str
    media_kind: str
    library_id: UUID | None
    library_name: str | None = None
    tags: list[AssetTagBrief] = Field(default_factory=list)
    created_by: str | None = None
    created_by_username: str | None = None
    created_at: datetime | None = None


class TaggedAssetsPage(BaseModel):
    items: list[ProjectAssetOut]
    total: int
    limit: int
    offset: int


def _parse_created_bound(raw: str | None, *, end_of_day: bool) -> datetime | None:
    """接受 YYYY-MM-DD 或 ISO datetime；日期按 UTC 日界。"""
    if raw is None:
        return None
    text = raw.strip()
    if not text:
        return None
    if len(text) == 10 and text[4] == "-" and text[7] == "-":
        try:
            y, m, d = (int(x) for x in text.split("-"))
        except ValueError as e:
            raise ValidationAppError("时间格式无效，请用 YYYY-MM-DD") from e
        if end_of_day:
            return datetime(y, m, d, 23, 59, 59, 999999, tzinfo=timezone.utc)
        return datetime(y, m, d, 0, 0, 0, tzinfo=timezone.utc)
    try:
        dt = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError as e:
        raise ValidationAppError("时间格式无效") from e
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


@router.get("/projects/{project_id}/assets", response_model=TaggedAssetsPage)
def search_project_assets(
    project_id: UUID,
    _: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    q: Annotated[
        str | None, Query(description="filename 子串，大小写不敏感")
    ] = None,
    media_kind: Annotated[
        list[Literal["image", "video"]],
        Query(description="可多值；省略则 image+video"),
    ] = [],
    tag_ids: Annotated[
        list[UUID], Query(description="标签并集；可多值，命中任一即可")
    ] = [],
    library_id: Annotated[
        UUID | None,
        Query(description="主归属素材库 Asset.library_id"),
    ] = None,
    created_by: Annotated[
        str | None, Query(description="上传/创建者 users.id")
    ] = None,
    created_from: Annotated[
        str | None, Query(description="入库时间起 YYYY-MM-DD 或 ISO")
    ] = None,
    created_to: Annotated[
        str | None, Query(description="入库时间止 YYYY-MM-DD 或 ISO")
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> TaggedAssetsPage:
    """项目级库可见素材检索；tag 并集；library 按主归属。分页（D14）。"""
    kinds: tuple[str, ...] = (
        tuple(dict.fromkeys(media_kind)) if media_kind else ("image", "video")
    )
    cond = [
        Asset.project_id == project_id,
        Asset.library_visible.is_(True),
        Asset.media_kind.in_(kinds),
    ]
    needle = (q or "").strip()
    if needle:
        cond.append(Asset.filename.ilike(f"%{needle}%"))
    if library_id is not None:
        lib = db.get(Library, library_id)
        if lib is None or lib.project_id != project_id:
            raise NotFoundError("素材库不存在")
        cond.append(Asset.library_id == library_id)
    uploader = (created_by or "").strip()
    if uploader:
        cond.append(Asset.created_by == uploader)
    start = _parse_created_bound(created_from, end_of_day=False)
    end = _parse_created_bound(created_to, end_of_day=True)
    if start is not None and end is not None and start > end:
        raise ValidationAppError("开始时间不能晚于结束时间")
    if start is not None:
        cond.append(Asset.created_at >= start)
    if end is not None:
        cond.append(Asset.created_at <= end)
    if tag_ids:
        unique_tags = list(dict.fromkeys(tag_ids))
        cond.append(
            Asset.id.in_(
                select(AssetTag.asset_id).where(
                    AssetTag.tag_id.in_(unique_tags)
                )
            )
        )
    stmt = select(Asset).where(*cond)
    total = int(
        db.scalar(select(func.count()).select_from(stmt.subquery())) or 0
    )
    assets = list(
        db.scalars(
            stmt.order_by(Asset.created_at.desc()).offset(offset).limit(limit)
        ).all()
    )
    lib_ids = {a.library_id for a in assets if a.library_id}
    lib_names: dict[UUID, str] = {}
    if lib_ids:
        for lid, name in db.execute(
            select(Library.id, Library.name).where(Library.id.in_(lib_ids))
        ):
            lib_names[lid] = name
    asset_ids = [a.id for a in assets]
    tags_by_asset: dict[UUID, list[AssetTagBrief]] = {
        aid: [] for aid in asset_ids
    }
    if asset_ids:
        rows = db.execute(
            select(AssetTag.asset_id, Tag.id, Tag.name)
            .join(Tag, Tag.id == AssetTag.tag_id)
            .where(AssetTag.asset_id.in_(asset_ids))
            .order_by(Tag.name)
        ).all()
        for aid, tid, tname in rows:
            tags_by_asset.setdefault(aid, []).append(
                AssetTagBrief(id=tid, name=tname)
            )
    names = usernames_for_ids(
        db, [a.created_by for a in assets if a.created_by]
    )
    return TaggedAssetsPage(
        items=[
            ProjectAssetOut(
                id=a.id,
                filename=a.filename,
                media_kind=a.media_kind,
                library_id=a.library_id,
                library_name=(
                    lib_names.get(a.library_id) if a.library_id else None
                ),
                tags=tags_by_asset.get(a.id, []),
                created_by=a.created_by,
                created_by_username=(
                    names.get(a.created_by) if a.created_by else None
                ),
                created_at=a.created_at,
            )
            for a in assets
        ],
        total=total,
        limit=limit,
        offset=offset,
    )
