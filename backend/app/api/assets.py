"""素材上传与内容 API。"""

from __future__ import annotations

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile
from fastapi.responses import FileResponse, Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import (
    WRITE_ROLES,
    CurrentUser,
    get_current_user,
    get_membership,
    has_any_role,
)
from app.core.errors import ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.asset import Asset
from app.models.library import Library
from app.models.frame_extract_job import FrameExtractJob
from app.services.assets import (
    content_disposition_attachment,
    delete_asset,
    get_asset_for_member,
    move_asset,
    read_asset_bytes,
    upload_image_to_library,
)
from app.services.video import VIDEO_EXTS, upload_video_to_library
from app.storage.factory import get_blob_store
from pathlib import PurePosixPath

router = APIRouter(tags=["assets"])
logger = get_logger("labeltrace.api.assets")


class AssetOut(BaseModel):
    id: UUID
    project_id: UUID
    media_kind: Literal["image", "video", "frame"]
    library_id: UUID | None
    library_visible: bool
    origin: str
    content_hash: str
    storage_backend: str
    storage_key: str
    filename: str
    source_path: str | None = None
    source_abspath: str | None = None
    mime: str | None
    width: int | None = None
    height: int | None = None
    duration_ms: int | None = None
    fps: float | None = None
    frame_count: int | None = None
    size_bytes: int | None = None
    parent_video_id: UUID | None = None
    frame_index: int | None = None
    extract_job_id: UUID | None = None
    # 视频是否已有成功抽帧任务；图片恒为 false。素材库列表填充。
    extracted: bool = False
    # 当前列表所在素材库（挂载上下文）；主归属仍看 library_id，二者可不同
    mounted_library_id: UUID | None = None

    model_config = {"from_attributes": True}


class LibraryAssetsPage(BaseModel):
    items: list[AssetOut]
    total: int
    limit: int
    offset: int


def _ensure_library_write(
    db: Session, library_id: UUID, user_id: str
) -> Library:
    library = db.get(Library, library_id)
    if library is None:
        raise NotFoundError("素材库不存在")
    m = get_membership(db, library.project_id, user_id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    if not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    return library


@router.post(
    "/libraries/{library_id}/assets",
    response_model=AssetOut,
    status_code=201,
)
def upload_library_asset(
    library_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    file: UploadFile = File(...),
) -> Asset:
    """同步路由：整文件读盘 + 视频 probe/封面 ffmpeg 会占 worker 线程，勿改成 async def 内同步 IO。"""
    _ensure_library_write(db, library_id, user.id)
    # UploadFile.read() 是 async；同步路由用底层 SpooledTemporaryFile
    data = file.file.read()
    if not data:
        raise ValidationAppError("空文件")
    name = file.filename or "upload.bin"
    ext = PurePosixPath(name.replace("\\", "/")).suffix.lower()
    ctype = file.content_type or ""
    if ext in VIDEO_EXTS or ctype.startswith("video/"):
        return upload_video_to_library(
            db,
            library_id=library_id,
            filename=name,
            data=data,
            content_type=file.content_type,
            user_id=user.id,
        )
    return upload_image_to_library(
        db,
        library_id=library_id,
        filename=name,
        data=data,
        content_type=file.content_type,
        user_id=user.id,
    )


@router.get("/libraries/{library_id}/assets", response_model=LibraryAssetsPage)
def list_library_assets(
    library_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    media_kind: Annotated[
        Literal["image", "video"] | None,
        Query(description="仅返回该类型；默认 image+video"),
    ] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> LibraryAssetsPage:
    library = db.get(Library, library_id)
    if library is None:
        raise NotFoundError("素材库不存在")
    m = get_membership(db, library.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    from app.models.library_asset import LibraryAsset

    kinds: tuple[str, ...] = (media_kind,) if media_kind else ("image", "video")
    base = (
        LibraryAsset.library_id == library_id,
        Asset.library_visible.is_(True),
        Asset.media_kind.in_(kinds),
    )
    total = (
        db.scalar(
            select(func.count())
            .select_from(Asset)
            .join(LibraryAsset, LibraryAsset.asset_id == Asset.id)
            .where(*base)
        )
        or 0
    )
    rows = list(
        db.scalars(
            select(Asset)
            .join(LibraryAsset, LibraryAsset.asset_id == Asset.id)
            .where(*base)
            .order_by(Asset.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    video_ids = [a.id for a in rows if a.media_kind == "video"]
    extracted_ids: set[UUID] = set()
    if video_ids:
        extracted_ids = set(
            db.scalars(
                select(FrameExtractJob.video_asset_id)
                .where(
                    FrameExtractJob.video_asset_id.in_(video_ids),
                    FrameExtractJob.status == "succeeded",
                )
                .distinct()
            ).all()
        )
    items = []
    for asset in rows:
        item = AssetOut.model_validate(asset)
        # 挂载上下文显式字段；禁止改写主归属 library_id
        item.mounted_library_id = library_id
        if asset.id in extracted_ids:
            item.extracted = True
        items.append(item)
    return LibraryAssetsPage(items=items, total=total, limit=limit, offset=offset)


class LibraryIngestRootsOut(BaseModel):
    """本素材库主归属 ingest 素材上显式写入的 source_root（去重）。"""

    roots: list[str]


@router.get(
    "/libraries/{library_id}/ingest-roots",
    response_model=LibraryIngestRootsOut,
)
def list_library_ingest_roots(
    library_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> LibraryIngestRootsOut:
    """只读 Asset.source_root；主归属须为本库。不做路径猜测，无字段则不展示。"""
    library = db.get(Library, library_id)
    if library is None:
        raise NotFoundError("素材库不存在")
    m = get_membership(db, library.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")

    rows = db.scalars(
        select(Asset.source_root).where(
            Asset.library_id == library_id,
            Asset.origin == "ingest",
            Asset.source_root.is_not(None),
            Asset.source_root != "",
        )
    ).all()
    roots = sorted({r for r in rows if r})
    return LibraryIngestRootsOut(roots=roots)


@router.get("/assets/{asset_id}", response_model=AssetOut)
def get_asset(
    asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Asset:
    return get_asset_for_member(db, asset_id, user.id)


class AssetRename(BaseModel):
    filename: str = Field(..., min_length=1, max_length=512)


@router.patch("/assets/{asset_id}", response_model=AssetOut)
def rename_asset(
    asset_id: UUID,
    body: AssetRename,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Asset:
    asset = get_asset_for_member(db, asset_id, user.id)
    m = get_membership(db, asset.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    filename = body.filename.strip()
    if not filename:
        raise ValidationAppError("文件名无效")
    # 仅改展示名；storage_key / 二进制不变
    asset.filename = filename
    db.commit()
    db.refresh(asset)
    logger.info(
        "asset_renamed asset_id=%s filename=%s storage_key=%s",
        asset_id,
        filename,
        asset.storage_key,
    )
    return asset


@router.get("/assets/{asset_id}/content")
def get_asset_content(
    asset_id: UUID,
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    """素材二进制（内网 P0：免登录，便于 <video>/<img> 原生 Range 播放）。

    列表与写操作仍须鉴权；知道 assetId 即可读内容。
    """
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise NotFoundError("素材不存在")
    store = get_blob_store(asset.storage_backend)
    media = asset.mime or "application/octet-stream"
    extra = {
        "X-Content-Hash": asset.content_hash,
        "X-Storage-Key": asset.storage_key,
        "Cache-Control": "private, max-age=3600",
    }
    # 能力探测，勿 isinstance 具体后端；本地路径可走 Range / FileResponse
    local = store.try_local_path(asset.storage_key)
    if local is not None:
        # Starlette FileResponse 对非 ASCII filename 不一定带 filename*；显式补 RFC5987
        disp = content_disposition_attachment(asset.filename).replace(
            "attachment;", "inline;", 1
        )
        return FileResponse(
            local,
            media_type=media,
            filename=asset.filename,
            content_disposition_type="inline",
            headers={**extra, "Content-Disposition": disp},
        )
    if not store.exists(asset.storage_key):
        logger.error(
            "blob_missing asset_id=%s key=%s", asset_id, asset.storage_key
        )
        raise NotFoundError("素材文件缺失")
    # 远程对象：整包读回（日后可改为预签名 / 流式 Range）
    body = read_asset_bytes(asset)
    return Response(
        content=body,
        media_type=media,
        headers={
            **extra,
            "Content-Disposition": content_disposition_attachment(asset.filename),
        },
    )


@router.get("/assets/{asset_id}/poster")
async def get_asset_poster(asset_id: UUID) -> Response:
    """视频列表封面：小 JPEG；缺失时 ffmpeg 生成并缓存。内网免登录。

    整段（短 DB + 可能的 ffmpeg）进线程池；不在此 Depends(get_db)，避免 Session 跨线程。
    """
    from starlette.concurrency import run_in_threadpool

    from app.services.poster import fetch_poster_jpeg

    body = await run_in_threadpool(fetch_poster_jpeg, asset_id)
    return Response(
        content=body,
        media_type="image/jpeg",
        headers={"Cache-Control": "private, max-age=86400"},
    )


class AssetMove(BaseModel):
    library_id: UUID = Field(..., description="目标素材库")


@router.post("/assets/{asset_id}/move", response_model=AssetOut)
def move_asset_api(
    asset_id: UUID,
    body: AssetMove,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Asset:
    return move_asset(
        db, asset_id=asset_id, target_library_id=body.library_id, user_id=user.id
    )


@router.delete("/assets/{asset_id}", status_code=204)
def delete_asset_api(
    asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> Response:
    delete_asset(db, asset_id=asset_id, user_id=user.id)
    return Response(status_code=204)
