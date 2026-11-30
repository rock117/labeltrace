"""素材库领域操作：删除子树等。"""

from __future__ import annotations

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.auth.deps import WRITE_ROLES, get_membership, has_any_role
from app.core.errors import ConflictError, ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.models.asset import Asset
from app.models.library import Library
from app.services.asset_refs import asset_has_references
from app.services.poster import poster_key_for
from app.storage.factory import get_blob_store

logger = get_logger("labeltrace.libraries")


def _collect_subtree_library_ids(db: Session, library: Library) -> list[UUID]:
    descendants = list(
        db.scalars(
            select(Library).where(
                Library.project_id == library.project_id,
                Library.path.like(f"{library.path}/%"),
            )
        ).all()
    )
    return [library.id, *[d.id for d in descendants]]


def _blob_targets_for_asset(asset: Asset) -> list[tuple[str, str]]:
    targets = [(asset.storage_backend, asset.storage_key)]
    if asset.media_kind == "video":
        targets.append(
            (asset.storage_backend, poster_key_for(asset.storage_key))
        )
    return targets


def delete_blobs_best_effort(targets: list[tuple[str, str]]) -> int:
    """删除 Blob；失败记日志并计数，不抛（元数据已提交时用）。"""
    errors = 0
    for backend, key in targets:
        try:
            get_blob_store(backend).delete(key)
        except Exception:
            errors += 1
            logger.exception(
                "blob_delete_failed backend=%s key=%s", backend, key
            )
    return errors


def delete_library(
    db: Session, *, library_id: UUID, user_id: str
) -> dict[str, int]:
    """删除素材库及子孙，并硬删其中库可见素材（及附属未入集 frame）。

    子树内任一素材仍被数据集/版本引用 → 整次拒绝。
    Blob 仅摘目录项（硬链不碰源文件）。
    """
    library = db.get(Library, library_id)
    if library is None:
        raise NotFoundError("素材库不存在")
    m = get_membership(db, library.project_id, user_id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")

    library_ids = _collect_subtree_library_ids(db, library)
    library_count = len(library_ids)

    media = list(
        db.scalars(
            select(Asset).where(
                Asset.library_id.in_(library_ids),
                Asset.library_visible.is_(True),
                Asset.media_kind.in_(("image", "video")),
            )
        ).all()
    )
    video_ids = [a.id for a in media if a.media_kind == "video"]
    frames: list[Asset] = []
    if video_ids:
        frames = list(
            db.scalars(
                select(Asset).where(
                    Asset.parent_video_id.in_(video_ids),
                    Asset.media_kind == "frame",
                )
            ).all()
        )

    # frame 须先于 video 删（parent_video_id RESTRICT）
    to_delete = [*frames, *media]
    referenced = [a for a in to_delete if asset_has_references(db, a.id)]
    if referenced:
        raise ConflictError(
            f"素材库内有 {len(referenced)} 个素材仍被数据集或版本引用，禁止删除",
            details={
                "referenced_count": len(referenced),
                "referenced_asset_ids": [str(a.id) for a in referenced[:20]],
            },
        )

    blob_targets: list[tuple[str, str]] = []
    for asset in to_delete:
        blob_targets.extend(_blob_targets_for_asset(asset))

    for asset in frames:
        db.delete(asset)
    db.flush()
    for asset in media:
        db.delete(asset)
    db.flush()

    # 子库由 DB ON DELETE CASCADE / ORM cascade 随根节点清除
    db.delete(library)
    db.commit()

    blob_errors = delete_blobs_best_effort(blob_targets)
    logger.info(
        "library_deleted library_id=%s libraries=%s assets=%s blob_errors=%s user_id=%s",
        library_id,
        library_count,
        len(to_delete),
        blob_errors,
        user_id,
    )
    return {
        "deleted_libraries": library_count,
        "deleted_assets": len(to_delete),
        "blob_errors": blob_errors,
    }
