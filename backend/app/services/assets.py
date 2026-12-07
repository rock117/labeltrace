"""素材上传与内容读取用例。"""

from __future__ import annotations

import hashlib
import mimetypes
from pathlib import PurePosixPath
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.models.asset import Asset
from app.models.library import Library
from app.models.library_asset import LibraryAsset
from app.storage.factory import get_blob_store, get_default_write_backend

logger = get_logger("labeltrace.assets")

IMAGE_MIME_PREFIXES = ("image/",)
ALLOWED_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}


def content_disposition_attachment(filename: str) -> str:
    """RFC 5987：ASCII fallback + UTF-8'' 编码文件名。"""
    from urllib.parse import quote

    ascii_name = "".join(c if 32 <= ord(c) < 127 and c not in '"\\' else "_" for c in filename)
    if not ascii_name:
        ascii_name = "download"
    encoded = quote(filename, safe="")
    return f"attachment; filename=\"{ascii_name}\"; filename*=UTF-8''{encoded}"


def _ext_from_filename(filename: str) -> str:
    ext = PurePosixPath(filename.replace("\\", "/")).suffix.lower()
    return ext if ext else ".bin"


def _storage_key(project_id: UUID, content_hash: str, ext: str) -> str:
    safe_ext = ext if ext.startswith(".") else f".{ext}"
    # 仅 ASCII 扩展名
    safe_ext = "".join(c for c in safe_ext if c.isalnum() or c == ".")[:16] or ".bin"
    return f"proj/{project_id}/assets/{content_hash}{safe_ext}"


def _sha256(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def sha256_file(path: str, *, chunk_size: int = 1024 * 1024) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            chunk = f.read(chunk_size)
            if not chunk:
                break
            digest.update(chunk)
    return digest.hexdigest()


def estimate_frame_count(
    *, duration_ms: int | None, fps: float | None
) -> int | None:
    """无容器 nb_frames 时按时长×帧率估算；不解码视频。"""
    if (
        duration_ms is None
        or fps is None
        or duration_ms <= 0
        or not (fps > 0)
    ):
        return None
    return max(1, int(round(duration_ms / 1000.0 * fps)))


def backfill_missing_media_meta(
    db: Session,
    asset: Asset,
    *,
    size_hint: int | None = None,
    commit: bool = False,
) -> bool:
    """补全历史素材缺失的 size_bytes / frame_count（上传去重命中或一次性回填）。

    size：优先 size_hint（本次上传字节数），否则 BlobStore.try_local_path 取本地文件大小；
    无本地路径时不猜。frame_count：仅 video，按时长×帧率估算，不跑 ffmpeg。
    """
    changed = False
    if asset.size_bytes is None:
        size: int | None = None
        if size_hint is not None and size_hint >= 0:
            size = int(size_hint)
        else:
            store = get_blob_store(asset.storage_backend)
            local = store.try_local_path(asset.storage_key)
            if local is not None:
                try:
                    size = int(local.stat().st_size)
                except OSError:
                    logger.warning(
                        "asset_size_stat_failed asset_id=%s path=%s",
                        asset.id,
                        local,
                    )
                    size = None
        if size is not None:
            asset.size_bytes = size
            changed = True
    if asset.media_kind == "video" and asset.frame_count is None:
        frames = estimate_frame_count(
            duration_ms=asset.duration_ms, fps=asset.fps
        )
        if frames is not None:
            asset.frame_count = frames
            changed = True
    if changed:
        if commit:
            db.commit()
            db.refresh(asset)
        else:
            db.flush()
        logger.info(
            "asset_meta_backfilled asset_id=%s size_bytes=%s frame_count=%s",
            asset.id,
            asset.size_bytes,
            asset.frame_count,
        )
    return changed


def link_asset_to_library(
    db: Session,
    asset: Asset,
    *,
    library_id: UUID,
    filename: str | None = None,
    commit: bool = True,
    size_hint: int | None = None,
) -> Asset:
    """把已有 Asset 挂到素材库（多库可共享同一份 Blob / 同一 asset_id）。

    不移动、不复制对象；MinIO / local 均只保留一条 storage_key。
    去重命中时可传 size_hint，顺带补全历史缺失的 size_bytes / frame_count。
    """
    if asset.media_kind not in ("image", "video"):
        raise ValidationAppError("仅 image/video 可挂入素材库")
    changed = False
    if not asset.library_visible:
        asset.library_visible = True
        changed = True
    if asset.library_id is None:
        asset.library_id = library_id
        changed = True
    if filename and asset.filename != filename:
        asset.filename = filename
        changed = True
    existing_link = db.get(LibraryAsset, (library_id, asset.id))
    if existing_link is None:
        db.add(LibraryAsset(library_id=library_id, asset_id=asset.id))
        changed = True
    if backfill_missing_media_meta(
        db, asset, size_hint=size_hint, commit=False
    ):
        changed = True
    if changed:
        if commit:
            db.commit()
            db.refresh(asset)
        else:
            db.flush()
        logger.info(
            "asset_linked asset_id=%s library_id=%s media_kind=%s",
            asset.id,
            library_id,
            asset.media_kind,
        )
    return asset


# 兼容旧名
attach_existing_to_library = link_asset_to_library


def ensure_new_asset_library_link(
    db: Session, *, asset: Asset, library_id: UUID
) -> None:
    """新建库可见素材后写入挂载行（调用方负责 commit）。"""
    if db.get(LibraryAsset, (library_id, asset.id)) is None:
        db.add(LibraryAsset(library_id=library_id, asset_id=asset.id))


def upload_image_to_library(
    db: Session,
    *,
    library_id: UUID,
    filename: str,
    data: bytes,
    content_type: str | None,
    user_id: str,
) -> Asset:
    library = db.get(Library, library_id)
    if library is None:
        raise NotFoundError("素材库不存在")

    name = (filename or "image.bin").strip() or "image.bin"
    ext = _ext_from_filename(name)
    mime = content_type or mimetypes.guess_type(name)[0] or "application/octet-stream"

    if ext not in ALLOWED_IMAGE_EXTS and not mime.startswith("image/"):
        raise ValidationAppError("仅支持图片上传（image）")

    digest = _sha256(data)
    existing = db.scalar(
        select(Asset).where(
            Asset.project_id == library.project_id,
            Asset.content_hash == digest,
        )
    )
    if existing is not None:
        logger.info(
            "asset_dedup_hit asset_id=%s content_hash=%s user_id=%s",
            existing.id,
            digest,
            user_id,
        )
        return link_asset_to_library(
            db,
            existing,
            library_id=library.id,
            filename=name,
            size_hint=len(data),
        )

    backend = get_default_write_backend()
    key = _storage_key(library.project_id, digest, ext)
    store = get_blob_store(backend)
    # MinIO / local：同 key 已存在则跳过写入，只建库挂载
    if not store.exists(key):
        store.put(key, data, content_type=mime)

    asset = Asset(
        project_id=library.project_id,
        media_kind="image",
        library_id=library.id,
        library_visible=True,
        origin="upload",
        content_hash=digest,
        storage_backend=backend,
        storage_key=key,
        filename=name,
        mime=mime,
        size_bytes=len(data),
        created_by=user_id,
    )
    db.add(asset)
    try:
        db.flush()
        ensure_new_asset_library_link(db, asset=asset, library_id=library.id)
        db.commit()
    except Exception:
        db.rollback()
        logger.exception(
            "asset_create_failed library_id=%s content_hash=%s",
            library_id,
            digest,
        )
        # 竞态去重
        existing = db.scalar(
            select(Asset).where(
                Asset.project_id == library.project_id,
                Asset.content_hash == digest,
            )
        )
        if existing is not None:
            return link_asset_to_library(
                db,
                existing,
                library_id=library.id,
                filename=name,
                size_hint=len(data),
            )
        raise
    db.refresh(asset)
    logger.info(
        "asset_uploaded asset_id=%s media_kind=image storage_key=%s filename=%s",
        asset.id,
        asset.storage_key,
        asset.filename,
    )
    return asset


def get_asset_for_member(db: Session, asset_id: UUID, user_id: str) -> Asset:
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise NotFoundError("素材不存在")
    from app.auth.deps import get_membership

    m = get_membership(db, asset.project_id, user_id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return asset


def read_asset_bytes(asset: Asset) -> bytes:
    store = get_blob_store(asset.storage_backend)
    if not store.exists(asset.storage_key):
        logger.error(
            "blob_missing asset_id=%s backend=%s key=%s",
            asset.id,
            asset.storage_backend,
            asset.storage_key,
        )
        raise NotFoundError("素材文件缺失")
    return b"".join(store.get(asset.storage_key))


def move_asset(
    db: Session,
    *,
    asset_id: UUID,
    target_library_id: UUID,
    user_id: str,
) -> Asset:
    asset = get_asset_for_member(db, asset_id, user_id)
    if not asset.library_visible:
        raise ValidationAppError("非库可见素材不能移动到素材库")
    target = db.get(Library, target_library_id)
    if target is None or target.project_id != asset.project_id:
        raise NotFoundError("目标素材库不存在")
    from app.auth.deps import WRITE_ROLES, get_membership, has_any_role
    from app.core.errors import ForbiddenError as _Forbidden

    m = get_membership(db, asset.project_id, user_id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise _Forbidden("权限不足")

    old_key = asset.storage_key
    # 移动 = 只保留目标库挂载（摘掉其它素材库上的同一 Asset）
    for link in list(
        db.scalars(
            select(LibraryAsset).where(LibraryAsset.asset_id == asset.id)
        ).all()
    ):
        if link.library_id != target.id:
            db.delete(link)
    db.flush()
    link_asset_to_library(db, asset, library_id=target.id, commit=False)
    asset.library_id = target.id
    db.commit()
    db.refresh(asset)
    logger.info(
        "asset_moved asset_id=%s library_id=%s storage_key=%s unchanged_key=%s",
        asset.id,
        target.id,
        asset.storage_key,
        old_key == asset.storage_key,
    )
    return asset


def delete_asset(db: Session, *, asset_id: UUID, user_id: str) -> None:
    from app.auth.deps import WRITE_ROLES, get_membership, has_any_role
    from app.core.errors import ConflictError, ForbiddenError as _Forbidden
    from app.services.asset_refs import asset_has_references
    from app.services.libraries import _blob_targets_for_asset, delete_blobs_best_effort

    asset = get_asset_for_member(db, asset_id, user_id)
    m = get_membership(db, asset.project_id, user_id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise _Forbidden("权限不足")
    if asset.media_kind == "video":
        # 有 frame 时 parent_video RESTRICT，不可直接删视频
        frames = list(
            db.scalars(
                select(Asset).where(
                    Asset.parent_video_id == asset.id,
                    Asset.media_kind == "frame",
                )
            ).all()
        )
        blocked = [f for f in frames if asset_has_references(db, f.id)]
        if blocked or asset_has_references(db, asset.id):
            raise ConflictError("素材或其抽帧仍被数据集或版本引用，禁止硬删")
        targets: list[tuple[str, str]] = []
        for f in frames:
            targets.extend(_blob_targets_for_asset(f))
            db.delete(f)
        db.flush()
        targets.extend(_blob_targets_for_asset(asset))
        key = asset.storage_key
        db.delete(asset)
        db.commit()
        errors = delete_blobs_best_effort(targets)
        if errors:
            logger.error(
                "asset_deleted_with_blob_errors asset_id=%s errors=%s",
                asset_id,
                errors,
            )
        logger.info("asset_deleted asset_id=%s key=%s", asset_id, key)
        return

    if asset_has_references(db, asset.id):
        raise ConflictError("素材仍被数据集或版本引用，禁止硬删")

    targets = _blob_targets_for_asset(asset)
    key = asset.storage_key
    db.delete(asset)
    db.commit()
    errors = delete_blobs_best_effort(targets)
    if errors:
        logger.error(
            "blob_delete_failed asset_id=%s key=%s errors=%s",
            asset_id,
            key,
            errors,
        )
        raise RuntimeError(f"对象存储删除失败（{errors}）")
    logger.info("asset_deleted asset_id=%s key=%s", asset_id, key)
