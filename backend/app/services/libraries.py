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
from app.models.library_asset import LibraryAsset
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
    """删除素材库及子孙。

    - 仅挂在本子树内的库可见素材：硬删（及未入集 frame）；若仍被数据集/版本引用则整次拒绝。
    - 同时挂在子树外其它素材库的：只摘掉对本子树的挂载，保留 Asset / Blob（MinIO 友好）。
    """
    library = db.get(Library, library_id)
    if library is None:
        raise NotFoundError("素材库不存在")
    m = get_membership(db, library.project_id, user_id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")

    library_ids = _collect_subtree_library_ids(db, library)
    library_count = len(library_ids)
    library_id_set = set(library_ids)

    links = list(
        db.scalars(
            select(LibraryAsset).where(LibraryAsset.library_id.in_(library_ids))
        ).all()
    )
    asset_ids = {link.asset_id for link in links}
    # 兼容尚未回填挂载表、仅写了 assets.library_id 的行
    legacy_ids = set(
        db.scalars(
            select(Asset.id).where(
                Asset.library_id.in_(library_ids),
                Asset.library_visible.is_(True),
                Asset.media_kind.in_(("image", "video")),
            )
        ).all()
    )
    asset_ids |= legacy_ids
    media = (
        list(
            db.scalars(
                select(Asset).where(
                    Asset.id.in_(asset_ids),
                    Asset.library_visible.is_(True),
                    Asset.media_kind.in_(("image", "video")),
                )
            ).all()
        )
        if asset_ids
        else []
    )

    # 仍挂在子树外的：只 unlink
    other_links = (
        list(
            db.scalars(
                select(LibraryAsset).where(
                    LibraryAsset.asset_id.in_(asset_ids),
                    LibraryAsset.library_id.not_in(library_ids),
                )
            ).all()
        )
        if asset_ids
        else []
    )
    shared_ids = {l.asset_id for l in other_links}
    exclusive = [a for a in media if a.id not in shared_ids]

    video_ids = [a.id for a in exclusive if a.media_kind == "video"]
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

    to_delete = [*frames, *exclusive]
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

    # 先摘本子树挂载（共享素材保留其它库挂载）
    for link in links:
        db.delete(link)
    db.flush()

    for asset in frames:
        db.delete(asset)
    db.flush()
    for asset in exclusive:
        db.delete(asset)
    db.flush()

    # 共享素材：若主展示库落在被删子树内，改指其它仍挂载的库
    for aid in shared_ids:
        asset = db.get(Asset, aid)
        if asset is None:
            continue
        if asset.library_id is None or asset.library_id in library_id_set:
            remain = db.scalar(
                select(LibraryAsset).where(LibraryAsset.asset_id == aid).limit(1)
            )
            asset.library_id = remain.library_id if remain else None

    db.delete(library)
    db.commit()

    blob_errors = delete_blobs_best_effort(blob_targets)
    logger.info(
        "library_deleted library_id=%s libraries=%s assets=%s unlinked_shared=%s "
        "blob_errors=%s user_id=%s",
        library_id,
        library_count,
        len(to_delete),
        len(shared_ids),
        blob_errors,
        user_id,
    )
    return {
        "deleted_libraries": library_count,
        "deleted_assets": len(to_delete),
        "blob_errors": blob_errors,
    }
