"""视频封面（列表缩略图）：旁路存 {storage_key}.poster.jpg。"""

from __future__ import annotations

import tempfile
from pathlib import Path
from uuid import UUID

from sqlalchemy.orm import Session

from app.core.errors import NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.media.ffmpeg import extract_poster_frame, write_bytes_to_temp
from app.models.asset import Asset
from app.services.assets import get_asset_for_member, read_asset_bytes
from app.storage.factory import get_blob_store
from app.storage.local import LocalFsBlobStore

logger = get_logger("labeltrace.poster")


def poster_key_for(storage_key: str) -> str:
    return f"{storage_key}.poster.jpg"


def ensure_video_poster(asset: Asset, *, at_sec: float | None = None) -> bytes:
    """返回封面 JPEG；不存在则用 ffmpeg 生成并写入 BlobStore。"""
    if asset.media_kind != "video":
        raise ValidationAppError("仅视频支持封面")
    store = get_blob_store(asset.storage_backend)
    key = poster_key_for(asset.storage_key)
    if store.exists(key):
        return b"".join(store.get(key))

    if not store.exists(asset.storage_key):
        raise NotFoundError("素材文件缺失")

    seek = at_sec
    if seek is None:
        if asset.duration_ms and asset.duration_ms > 2000:
            seek = min(1.0, asset.duration_ms / 1000.0 * 0.05)
        else:
            seek = 0.1

    tmp_v: Path | None = None
    tmp_p: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as f:
            tmp_p = Path(f.name)

        if isinstance(store, LocalFsBlobStore):
            video_path = store.local_path(asset.storage_key)
            extract_poster_frame(video_path, tmp_p, at_sec=seek)
        else:
            video_bytes = read_asset_bytes(asset)
            ext = Path(asset.filename or "video.mp4").suffix or ".mp4"
            tmp_v = write_bytes_to_temp(video_bytes, ext)
            extract_poster_frame(tmp_v, tmp_p, at_sec=seek)

        data = tmp_p.read_bytes()
    finally:
        for p in (tmp_v, tmp_p):
            if p is not None:
                try:
                    p.unlink(missing_ok=True)
                except OSError:
                    pass

    store.put(key, data, content_type="image/jpeg")
    logger.info(
        "poster_created asset_id=%s key=%s bytes=%s",
        asset.id,
        key,
        len(data),
    )
    return data


def load_video_asset_for_poster(db: Session, asset_id: UUID) -> Asset:
    """读视频 Asset 并释放连接；返回已 expunge 的实例，供后续 ffmpeg 使用。"""
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise NotFoundError("素材不存在")
    if asset.media_kind != "video":
        raise ValidationAppError("仅视频有封面")
    db.expunge(asset)
    db.commit()
    db.close()
    return asset


def fetch_poster_jpeg(asset_id: UUID) -> bytes:
    """自管短会话：查元数据 → 还连接 → ffmpeg。供 HTTP 线程池调用（勿跨线程传 Session）。"""
    db = SessionLocal()
    try:
        asset = load_video_asset_for_poster(db, asset_id)
        db = None  # 已在 load 内 close
    finally:
        if db is not None:
            db.close()
    return ensure_video_poster(asset)


def get_poster_bytes(db: Session, asset_id: UUID) -> bytes:
    """内网免登录读封面。生成封面前释放 DB 连接，避免 ffmpeg 占满连接池。"""
    asset = load_video_asset_for_poster(db, asset_id)
    return ensure_video_poster(asset)


def try_write_poster_from_path(
    video_path: Path,
    *,
    storage_key: str,
    storage_backend: str,
    duration_ms: int | None = None,
) -> bool:
    """从本地视频路径写旁路封面；失败只打日志。供入库/上传预生成，减轻列表冷启动。"""
    store = get_blob_store(storage_backend)
    key = poster_key_for(storage_key)
    if store.exists(key):
        return True
    seek = (
        min(1.0, duration_ms / 1000.0 * 0.05)
        if duration_ms is not None and duration_ms > 2000
        else 0.1
    )
    tmp_p: Path | None = None
    try:
        with tempfile.NamedTemporaryFile(delete=False, suffix=".jpg") as f:
            tmp_p = Path(f.name)
        extract_poster_frame(video_path, tmp_p, at_sec=seek)
        data = tmp_p.read_bytes()
        store.put(key, data, content_type="image/jpeg")
        logger.info(
            "poster_pregenerated key=%s bytes=%s path=%s",
            key,
            len(data),
            video_path,
        )
        return True
    except Exception:
        logger.exception("poster_pregenerate_failed key=%s path=%s", key, video_path)
        return False
    finally:
        if tmp_p is not None:
            try:
                tmp_p.unlink(missing_ok=True)
            except OSError:
                pass


def get_poster_for_member(
    db: Session, asset_id: UUID, user_id: str
) -> tuple[Asset, bytes]:
    asset = get_asset_for_member(db, asset_id, user_id)
    if asset.media_kind != "video":
        raise ValidationAppError("仅视频有封面")
    db.expunge(asset)
    db.commit()
    db.close()
    data = ensure_video_poster(asset)
    return asset, data
