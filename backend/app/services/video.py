"""视频上传与元数据。"""

from __future__ import annotations

import mimetypes
import tempfile
from pathlib import Path
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.media.ffmpeg import extract_poster_frame, probe_video, write_bytes_to_temp
from app.models.asset import Asset
from app.models.library import Library
from app.services.assets import (
    _ext_from_filename,
    _sha256,
    _storage_key,
    ensure_new_asset_library_link,
    link_asset_to_library,
)
from app.services.poster import poster_key_for
from app.storage.factory import get_blob_store, get_default_write_backend

logger = get_logger("labeltrace.video")

VIDEO_EXTS = {".mp4", ".mov", ".avi", ".mkv", ".webm", ".m4v"}


def upload_video_to_library(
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

    name = (filename or "video.mp4").strip() or "video.mp4"
    ext = _ext_from_filename(name)
    mime = content_type or mimetypes.guess_type(name)[0] or "video/mp4"
    if ext not in VIDEO_EXTS and not (mime or "").startswith("video/"):
        raise ValidationAppError("仅支持视频上传")

    project_id = library.project_id
    library_pk = library.id
    digest = _sha256(data)
    existing = db.scalar(
        select(Asset).where(
            Asset.project_id == project_id,
            Asset.content_hash == digest,
        )
    )
    if existing is not None:
        logger.info(
            "video_dedup_hit asset_id=%s content_hash=%s",
            existing.id,
            digest,
        )
        return link_asset_to_library(
            db,
            existing,
            library_id=library_pk,
            filename=name,
            size_hint=len(data),
        )

    # 归还请求会话连接后再 probe/ffmpeg；Depends(get_db) finally 对已 close 会话安全
    db.commit()
    db.close()

    tmp: Path | None = None
    poster_tmp: Path | None = None
    poster_bytes: bytes | None = None
    try:
        tmp = write_bytes_to_temp(data, ext or ".mp4")
        meta = probe_video(tmp)
        with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as f:
            poster_tmp = Path(f.name)
        seek = (
            min(1.0, meta.duration_ms / 1000.0 * 0.05)
            if meta.duration_ms > 2000
            else 0.1
        )
        try:
            extract_poster_frame(tmp, poster_tmp, at_sec=seek)
            poster_bytes = poster_tmp.read_bytes()
        except Exception:
            logger.exception("video_poster_on_upload_failed hash=%s", digest)
            poster_bytes = None
    finally:
        for p in (tmp, poster_tmp):
            if p is not None:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    logger.warning("temp_video_cleanup_failed path=%s", p)

    backend = get_default_write_backend()
    key = _storage_key(project_id, digest, ext or ".mp4")
    store = get_blob_store(backend)
    if not store.exists(key):
        store.put(key, data, content_type=mime)
    if poster_bytes and not store.exists(poster_key_for(key)):
        store.put(poster_key_for(key), poster_bytes, content_type="image/jpeg")

    write_db = SessionLocal()
    try:
        existing = write_db.scalar(
            select(Asset).where(
                Asset.project_id == project_id,
                Asset.content_hash == digest,
            )
        )
        if existing is not None:
            return link_asset_to_library(
                write_db,
                existing,
                library_id=library_pk,
                filename=name,
                size_hint=len(data),
            )
        asset = Asset(
            project_id=project_id,
            media_kind="video",
            library_id=library_pk,
            library_visible=True,
            origin="upload",
            content_hash=digest,
            storage_backend=backend,
            storage_key=key,
            filename=name,
            mime=mime,
            width=meta.width,
            height=meta.height,
            duration_ms=meta.duration_ms,
            fps=meta.fps,
            frame_count=meta.resolved_frame_count(),
            size_bytes=len(data),
            created_by=user_id,
        )
        write_db.add(asset)
        try:
            write_db.flush()
            ensure_new_asset_library_link(
                write_db, asset=asset, library_id=library_pk
            )
            write_db.commit()
        except Exception:
            write_db.rollback()
            logger.exception("video_create_failed content_hash=%s", digest)
            existing = write_db.scalar(
                select(Asset).where(
                    Asset.project_id == project_id,
                    Asset.content_hash == digest,
                )
            )
            if existing is not None:
                return link_asset_to_library(
                    write_db,
                    existing,
                    library_id=library_pk,
                    filename=name,
                    size_hint=len(data),
                )
            raise
        write_db.refresh(asset)
        write_db.expunge(asset)
        logger.info(
            "video_uploaded asset_id=%s duration_ms=%s fps=%s frame_count=%s "
            "size_bytes=%s %sx%s",
            asset.id,
            asset.duration_ms,
            asset.fps,
            asset.frame_count,
            asset.size_bytes,
            asset.width,
            asset.height,
        )
        return asset
    finally:
        write_db.close()
