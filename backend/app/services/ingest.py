"""服务端硬链接入库：扫盘 → 同 FS 硬链 → 写 Library/Asset（可重跑增量）。"""

from __future__ import annotations

import mimetypes
import os
from datetime import datetime, timezone
from pathlib import Path, PurePosixPath
from typing import Any
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.auth.deps import OWNER_ROLES, get_membership, has_any_role
from app.core.config import get_settings
from app.core.errors import ConflictError, ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.models.annotation import Annotation
from app.models.asset import Asset
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.models.library import Library
from app.models.ingest_run import IngestRun
from app.models.job import Job
from app.models.project import Project
from app.services.assets import (
    _storage_key,
    ensure_new_asset_library_link,
    link_asset_to_library,
    sha256_file,
)
from app.services.assignment import default_owner_assignee_id
from app.services.export_yolo import PROFILE_SHAPE_TYPE, image_size_from_bytes
from app.services.import_yolo import (
    _ensure_classes,
    _ensure_profile_annotation_type,
    _infer_split_and_role,
    _IMAGE_EXTS,
    decode_yolo_line,
    parse_data_yaml_kpt_shape,
    parse_data_yaml_names,
    parse_data_yaml_task,
    resolve_import_profile,
)
from app.services.video import VIDEO_EXTS
from app.storage.base import BlobStore
from app.storage.factory import get_blob_store, get_default_write_backend

logger = get_logger("labeltrace.ingest")

_SKIP_DIR_NAMES = {".git", "__pycache__", ".cache", "Thumbs.db"}


def split_allow_roots_text(raw: str | None) -> list[str]:
    """把白名单原文拆成路径字符串列表（`;` / 换行）。"""
    normalized = (raw or "").replace("\n", ";")
    return [p.strip() for p in normalized.split(";") if p.strip()]


def join_allow_roots(roots: list[str]) -> str:
    return ";".join(p.strip() for p in roots if p and str(p).strip())


def effective_ingest_allow_roots_raw(
    db: Session | None = None,
) -> tuple[str, str]:
    """生效白名单原文与来源。

    返回 ``(raw, source)``：``source`` 为 ``database`` 或 ``environment``。
    库中 ``system_settings.ingest_allow_roots`` 非 NULL 时覆盖环境变量。
    """
    if db is not None:
        from app.models.system_setting import SystemSetting

        row = db.get(SystemSetting, 1)
        if row is not None and row.ingest_allow_roots is not None:
            return row.ingest_allow_roots, "database"
    return get_settings().ingest_allow_roots or "", "environment"


def parse_allow_roots(
    raw: str | None = None,
    *,
    db: Session | None = None,
) -> list[Path]:
    """解析入库白名单根。Linux / Windows 统一用 `;` 分隔（也接受换行）。

    ``raw`` 显式传入时只解析该字符串；否则按「库优先，否则环境变量」取生效值。
    """
    if raw is not None:
        text = raw
    else:
        text, _ = effective_ingest_allow_roots_raw(db)
    return [Path(s).expanduser() for s in split_allow_roots_text(text)]


def probe_allow_root(path_str: str) -> dict[str, Any]:
    """探测白名单根是否可用（存在、为目录、可读/可遍历）。不抛业务异常。"""
    raw = (path_str or "").strip()
    out: dict[str, Any] = {
        "path": raw,
        "ok": False,
        "exists": False,
        "is_dir": False,
        "readable": False,
        "message": "",
    }
    if not raw:
        out["message"] = "路径为空"
        return out
    path = Path(raw).expanduser()
    try:
        resolved = path.resolve(strict=False)
    except OSError as e:
        out["message"] = f"无法解析路径：{e}"
        return out
    out["path"] = str(resolved)
    try:
        exists = resolved.exists()
    except OSError as e:
        out["message"] = f"无法检查是否存在：{e}"
        return out
    out["exists"] = exists
    if not exists:
        out["message"] = "目录不存在"
        return out
    try:
        is_dir = resolved.is_dir()
    except OSError as e:
        out["message"] = f"无法判断是否为目录：{e}"
        return out
    out["is_dir"] = is_dir
    if not is_dir:
        out["message"] = "不是目录"
        return out
    try:
        readable = os.access(resolved, os.R_OK)
        # Unix 进目录需要 X；Windows 上对目录通常恒为 True
        traversable = os.access(resolved, os.X_OK)
    except OSError as e:
        out["message"] = f"无法检查权限：{e}"
        return out
    out["readable"] = bool(readable and traversable)
    if not readable:
        out["message"] = "不可读"
        return out
    if not traversable:
        out["message"] = "不可进入（缺少遍历权限）"
        return out
    out["ok"] = True
    out["message"] = "可用"
    return out


def require_usable_allow_root(path_str: str) -> str:
    """校验路径可作为白名单根；通过则返回规范化绝对路径字符串。"""
    st = probe_allow_root(path_str)
    if not st["ok"]:
        raise ValidationAppError(f"{path_str.strip() or '（空）'}：{st['message']}")
    return str(st["path"])


def resolve_allowed_dir(
    raw: str,
    *,
    allow_roots: list[Path] | None = None,
    db: Session | None = None,
) -> Path:
    if not raw or not str(raw).strip():
        raise ValidationAppError("路径不能为空")
    path = Path(str(raw).strip()).expanduser()
    try:
        resolved = path.resolve(strict=True)
    except FileNotFoundError as e:
        raise ValidationAppError(f"路径不存在: {path}") from e
    if not resolved.is_dir():
        raise ValidationAppError(f"不是目录: {resolved}")
    roots = (
        allow_roots
        if allow_roots is not None
        else parse_allow_roots(db=db)
    )
    if not roots:
        raise ValidationAppError(
            "未配置入库白名单根目录，无法从页面加载服务器目录"
        )
    for root in roots:
        try:
            root_res = root.resolve()
        except OSError as e:
            # 配置的允许根不可解析时跳过该根，继续试其它根
            logger.warning("ingest_allow_root_unresolvable root=%s err=%s", root, e)
            continue
        try:
            resolved.relative_to(root_res)
            return resolved
        except ValueError:
            # 不在该根下：尝试下一允许根（非错误）
            continue
    raise ValidationAppError("路径不在允许的根目录内")


def _rel_posix(root: Path, file: Path) -> str:
    rel = file.relative_to(root).as_posix()
    return rel.lstrip("/")


def _image_size_file(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as f:
            head = f.read(65536)
        return image_size_from_bytes(head)
    except OSError as e:
        # 读尺寸失败：入库仍可继续，宽高留空
        logger.warning("ingest_image_size_failed path=%s err=%s", path, e)
        return None


def _walk_media_files(root: Path) -> list[Path]:
    files: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in _SKIP_DIR_NAMES and not d.startswith(".")
        ]
        for name in filenames:
            if name.startswith("."):
                continue
            ext = Path(name).suffix.lower()
            if ext in _IMAGE_EXTS or ext in VIDEO_EXTS:
                files.append(Path(dirpath) / name)
    files.sort()
    return files


def _find_data_yaml_dir(root: Path) -> Path | None:
    found: list[Path] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIR_NAMES]
        for name in filenames:
            if name.lower() == "data.yaml":
                found.append(Path(dirpath) / name)
    if not found:
        return None
    found.sort(key=lambda p: (len(p.relative_to(root).parts), len(str(p))))
    return found[0]


def _iter_yolo_images(root: Path) -> tuple[list[str], str | None, int | None, list[dict[str, Any]]]:
    yaml_path = _find_data_yaml_dir(root)
    if yaml_path is None:
        raise ValidationAppError("YOLO 目录缺少 data.yaml")
    yaml_text = yaml_path.read_text(encoding="utf-8")
    classes = parse_data_yaml_names(yaml_text)
    if not classes:
        raise ValidationAppError("data.yaml names 为空")
    task_hint = parse_data_yaml_task(yaml_text)
    kpt_count = parse_data_yaml_kpt_shape(yaml_text)

    labels: dict[tuple[str, str], str] = {}
    images: list[tuple[str, Path, str, str]] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d not in _SKIP_DIR_NAMES]
        for name in filenames:
            if name.startswith("."):
                continue
            path = Path(dirpath) / name
            rel = _rel_posix(root, path)
            split, role, filename = _infer_split_and_role(rel)
            ext = Path(filename).suffix.lower()
            stem = Path(filename).stem
            if role == "labels" and ext == ".txt":
                try:
                    labels[(split or "_", stem)] = path.read_text(encoding="utf-8")
                except UnicodeDecodeError:
                    labels[(split or "_", stem)] = ""
            elif role == "images" and ext in _IMAGE_EXTS:
                images.append((split or "train", path, filename, stem))

    if not images:
        raise ValidationAppError("未找到图像（期望 train|val|test/images）")

    rows: list[dict[str, Any]] = []
    for split, path, filename, stem in images:
        label_text = labels.get((split, stem))
        if label_text is None:
            label_text = labels.get(("_", stem), "")
        rows.append(
            {
                "split": split if split in ("train", "val", "test") else "train",
                "path": path,
                "source_path": _rel_posix(root, path),
                "filename": filename,
                "stem": stem,
                "label_text": label_text,
            }
        )
    return classes, task_hint, kpt_count, rows


def _ensure_library_chain(
    db: Session,
    *,
    project_id: UUID,
    rel_dir: str,
    cache: dict[str, Library],
    created_by: str | None = None,
) -> Library | None:
    """按相对路径段创建/复用嵌套素材库（rel_dir 来自 OS 目录树，产品侧为素材库）。"""
    parts = [p for p in rel_dir.replace("\\", "/").split("/") if p and p != "."]
    if not parts:
        return None
    parent: Library | None = None
    acc: list[str] = []
    for name in parts:
        acc.append(name)
        key = "/".join(acc)
        if key in cache:
            parent = cache[key]
            continue
        parent_id = parent.id if parent else None
        existing = db.scalar(
            select(Library).where(
                Library.project_id == project_id,
                Library.parent_id == parent_id if parent_id is not None else Library.parent_id.is_(None),
                Library.name == name,
            )
        )
        if existing is not None:
            cache[key] = existing
            parent = existing
            continue
        library = Library(
            project_id=project_id,
            parent_id=parent_id,
            name=name,
            path=key,
            created_by=created_by,
        )
        try:
            with db.begin_nested():
                db.add(library)
                db.flush()
        except IntegrityError:
            existing = db.scalar(
                select(Library).where(
                    Library.project_id == project_id,
                    Library.parent_id == parent_id if parent_id is not None else Library.parent_id.is_(None),
                    Library.name == name,
                )
            )
            if existing is None:
                raise
            cache[key] = existing
            parent = existing
            continue
        cache[key] = library
        parent = library
    return parent


def _hardlink_asset(
    db: Session,
    *,
    project_id: UUID,
    path: Path,
    filename: str,
    source_path: str,
    source_root: str,
    library: Library | None,
    library_visible: bool,
    media_kind: str,
    store: BlobStore,
    backend: str,
    created_by: str | None = None,
) -> tuple[Asset, str]:
    """返回 (asset, 'created'|'linked'|'reused')。

    source_root 必须为当次入库根（media_root/yolo_root）的显式绝对路径，
    禁止调用方省略后由路径猜测补全。
    """
    root = (source_root or "").strip()
    if not root:
        raise ValidationAppError("硬链接入库缺少显式 source_root")
    digest = sha256_file(str(path))
    existing = db.scalar(
        select(Asset).where(
            Asset.project_id == project_id,
            Asset.content_hash == digest,
            Asset.media_kind == media_kind,
        )
    )
    ext = PurePosixPath(filename).suffix.lower() or (".mp4" if media_kind == "video" else ".jpg")
    mime = mimetypes.guess_type(filename)[0]
    if existing is not None:
        if library_visible and library is not None:
            link_asset_to_library(
                db, existing, library_id=library.id, commit=False
            )
        if not existing.source_path:
            existing.source_path = source_path
        if not existing.source_abspath:
            existing.source_abspath = str(path.resolve())
        # 仅在尚无显式根时写入；已有根不覆盖（避免二次入库改写历史来源）
        if not existing.source_root:
            existing.source_root = root
        db.flush()
        return existing, "reused"

    key = _storage_key(project_id, digest, ext)
    try:
        store.hardlink_from(key, str(path))
    except OSError as e:
        raise ValidationAppError(str(e)) from e

    size = _image_size_file(path) if media_kind == "image" else None
    w, h = size if size else (None, None)
    try:
        size_bytes = int(path.stat().st_size)
    except OSError:
        size_bytes = None
    duration_ms = None
    fps = None
    frame_count = None
    if media_kind == "video":
        from app.media.ffmpeg import probe_video

        try:
            meta = probe_video(path)
            w, h = meta.width, meta.height
            duration_ms = meta.duration_ms
            fps = meta.fps
            frame_count = meta.resolved_frame_count()
        except Exception:
            logger.exception("ingest_video_probe_failed path=%s", path)
    asset = Asset(
        project_id=project_id,
        media_kind=media_kind,
        library_id=library.id if library else None,
        library_visible=library_visible,
        origin="ingest",
        content_hash=digest,
        storage_backend=backend,
        storage_key=key,
        filename=filename,
        source_path=source_path,
        source_abspath=str(path.resolve()),
        source_root=root,
        width=w,
        height=h,
        mime=mime,
        duration_ms=duration_ms,
        fps=fps,
        frame_count=frame_count,
        size_bytes=size_bytes,
        created_by=created_by,
    )
    db.add(asset)
    db.flush()
    if library_visible and library is not None:
        ensure_new_asset_library_link(db, asset=asset, library_id=library.id)
        db.flush()
    # 视频入库即预写封面，避免列表冷启动 N 次 ffmpeg 打满 API 线程池
    if media_kind == "video":
        from app.services.poster import try_write_poster_from_path

        try_write_poster_from_path(
            path,
            storage_key=key,
            storage_backend=backend,
            duration_ms=duration_ms,
        )
    return asset, "linked"


def _replace_dataset_member_by_source(
    db: Session,
    *,
    dataset_id: UUID,
    source_path: str,
    new_asset: Asset,
    split: str,
    assignee: str | None,
    actor_user_id: str | None = None,
) -> None:
    """按 (source_root, source_path) 替换同根同相对路径的旧成员。

    禁止仅用 source_path：不同入库根下相对路径可碰撞。
    无显式 source_root 时不做替换（只确保新成员存在）。
    """
    root = (new_asset.source_root or "").strip()
    if root:
        old_ids = list(
            db.scalars(
                select(Asset.id).where(
                    Asset.project_id == new_asset.project_id,
                    Asset.source_root == root,
                    Asset.source_path == source_path,
                    Asset.id != new_asset.id,
                )
            ).all()
        )
        for oid in old_ids:
            from app.db.soft_delete import INCLUDE_DELETED, mark_deleted

            row = db.get(
                DatasetAsset,
                (dataset_id, oid),
                execution_options=INCLUDE_DELETED,
            )
            if row is not None and row.is_deleted == 0:
                mark_deleted(row, None)
    from app.db.soft_delete import INCLUDE_DELETED, restore_deleted

    member = db.get(
        DatasetAsset,
        (dataset_id, new_asset.id),
        execution_options=INCLUDE_DELETED,
    )
    from app.services.assignment import apply_assignee

    if member is not None and member.is_deleted == 1:
        restore_deleted(member)
        member.split = split
        apply_assignee(
            member,
            assignee_user_id=assignee,
            actor_user_id=actor_user_id,
        )
    elif member is None:
        row = DatasetAsset(
            dataset_id=dataset_id,
            asset_id=new_asset.id,
            split=split,
        )
        apply_assignee(
            row,
            assignee_user_id=assignee,
            actor_user_id=actor_user_id,
        )
        db.add(row)
    else:
        member.split = split


def create_ingest_run(
    db: Session,
    *,
    project_id: UUID,
    user_id: str,
    media_root: str | None,
    yolo_root: str | None,
    dataset_name: str | None,
    dataset_id: UUID | None,
    profile: str | None,
    enqueue_job,
) -> IngestRun:
    if db.get(Project, project_id) is None:
        raise NotFoundError("项目不存在")
    m = get_membership(db, project_id, user_id)
    if m is None or not has_any_role(m, OWNER_ROLES):
        raise ForbiddenError("仅负责人可从服务器目录加载")

    store = get_blob_store()
    if not store.supports_hardlink():
        raise ValidationAppError(
            f"当前存储后端（{store.backend_id}）不支持硬链接入库；请使用 BLOB_BACKEND=local"
        )

    media = (media_root or "").strip() or None
    yolo = (yolo_root or "").strip() or None
    if not media and not yolo:
        raise ValidationAppError("请填写素材根目录或 YOLO 根目录")
    if yolo and (profile is None or not str(profile).strip()):
        raise ValidationAppError(
            "加载 YOLO 须指定任务类型（detect/segment/obb/pose/classify）"
        )

    busy = db.scalar(
        select(IngestRun).where(
            IngestRun.project_id == project_id,
            IngestRun.status.in_(("pending", "running")),
        )
    )
    if busy is not None:
        raise ConflictError("已有加载任务进行中，请等待完成后再跑（可重复加载以更新）")

    allow = parse_allow_roots(db=db)
    media_resolved = resolve_allowed_dir(media, allow_roots=allow) if media else None
    yolo_resolved = resolve_allowed_dir(yolo, allow_roots=allow) if yolo else None

    check_src = media_resolved or yolo_resolved
    assert check_src is not None
    if not store.same_filesystem(check_src):
        raise ValidationAppError(
            "源目录与对象存储根不在同一文件系统，无法硬链接"
        )

    ds: Dataset | None = None
    resolved_profile: str | None = None
    if yolo_resolved is not None:
        if dataset_id is not None:
            ds = db.get(Dataset, dataset_id)
            if ds is None or ds.project_id != project_id:
                raise NotFoundError("数据集不存在")
        elif dataset_name and dataset_name.strip():
            ds = Dataset(
                project_id=project_id,
                name=dataset_name.strip(),
                enabled_annotation_types=["rect"],
                created_by=user_id,
            )
            db.add(ds)
            db.flush()
            from app.services.project_classes import enable_all_project_classes

            enable_all_project_classes(db, ds.id, project_id)
        else:
            raise ValidationAppError("加载 YOLO 时请指定数据集名称或已有数据集")
        resolved_profile = resolve_import_profile(explicit=profile, yaml_task=None)

    run = IngestRun(
        project_id=project_id,
        dataset_id=ds.id if ds else None,
        media_root=str(media_resolved) if media_resolved else None,
        yolo_root=str(yolo_resolved) if yolo_resolved else None,
        profile=resolved_profile,
        status="pending",
        stats={},
        created_by=user_id,
    )
    db.add(run)
    db.commit()
    db.refresh(run)

    job = enqueue_job(
        db,
        "server_ingest",
        {"ingest_id": str(run.id)},
        project_id=project_id,
        created_by=user_id,
    )
    run.job_id = job.id
    db.commit()
    db.refresh(run)
    logger.info(
        "ingest_enqueued ingest_id=%s project_id=%s media=%s yolo=%s",
        run.id,
        project_id,
        run.media_root,
        run.yolo_root,
    )
    return run


def _touch_progress(
    db: Session,
    *,
    run: IngestRun,
    job: Job | None,
    done: int,
    total: int,
    stats: dict[str, Any],
) -> None:
    run.stats = {**stats, "processed": done, "total": total}
    if job is not None and total > 0:
        job.progress = min(0.99, done / total)
        job.result = dict(run.stats)
    if done == 0 or done == total or done % 10 == 0:
        db.commit()


def run_ingest(ingest_id: UUID) -> dict[str, Any]:
    db = SessionLocal()
    try:
        run = db.get(IngestRun, ingest_id)
        if run is None:
            raise NotFoundError("加载记录不存在")
        run.status = "running"
        db.commit()
        job = db.get(Job, run.job_id) if run.job_id else None

        store = get_blob_store()
        if not store.supports_hardlink():
            raise ValidationAppError(
                f"当前存储后端（{store.backend_id}）不支持硬链接入库"
            )
        backend = store.backend_id

        stats: dict[str, Any] = {
            "created": 0,
            "linked": 0,
            "reused": 0,
            "libraryFiles": 0,
            "yoloImages": 0,
            "annotated": 0,
            "membersAdded": 0,
        }
        library_cache: dict[str, Library] = {}
        media_files: list[Path] = []
        yolo_rows: list[dict[str, Any]] = []
        classes: list[str] = []
        kpt_count: int | None = None

        if run.media_root:
            media_files = _walk_media_files(Path(run.media_root))
            stats["libraryFiles"] = len(media_files)
        if run.yolo_root:
            classes, _hint, kpt_count, yolo_rows = _iter_yolo_images(Path(run.yolo_root))
            stats["yoloImages"] = len(yolo_rows)
            stats["classes"] = classes

        total = len(media_files) + len(yolo_rows) or 1
        done = 0

        media_root = Path(run.media_root) if run.media_root else None
        for path in media_files:
            rel = _rel_posix(media_root, path) if media_root else path.name
            parent_rel = str(PurePosixPath(rel).parent)
            if parent_rel in (".", ""):
                # 根下文件：素材库名必须来自显式 media_root，禁止虚构 "ingest"
                if media_root is None:
                    raise ValidationAppError(
                        "素材入库缺少 media_root，无法确定素材库路径"
                    )
                parent_rel = media_root.name
            library = _ensure_library_chain(
                db,
                project_id=run.project_id,
                rel_dir=parent_rel,
                cache=library_cache,
                created_by=run.created_by,
            )
            ext = path.suffix.lower()
            kind = "video" if ext in VIDEO_EXTS else "image"
            _asset, action = _hardlink_asset(
                db,
                project_id=run.project_id,
                path=path,
                filename=path.name,
                source_path=rel,
                source_root=run.media_root or "",
                library=library,
                library_visible=True,
                media_kind=kind,
                store=store,
                backend=backend,
                created_by=run.created_by,
            )
            stats[action] = int(stats.get(action, 0)) + 1
            done += 1
            _touch_progress(db, run=run, job=job, done=done, total=total, stats=stats)

        ds: Dataset | None = None
        if run.dataset_id:
            ds = db.get(Dataset, run.dataset_id)
        if yolo_rows and ds is None:
            raise ValidationAppError("YOLO 加载缺少目标数据集")

        if yolo_rows and ds is not None:
            profile = resolve_import_profile(explicit=run.profile, yaml_task=None)
            member_count = int(
                db.scalar(
                    select(func.count())
                    .select_from(DatasetAsset)
                    .where(DatasetAsset.dataset_id == ds.id)
                )
                or 0
            )
            class_ids = _ensure_classes(
                db,
                ds.id,
                classes,
                replace_enabled=member_count == 0,
            )
            _ensure_profile_annotation_type(ds, profile)
            assignee = default_owner_assignee_id(db, ds.project_id, run.created_by)
            yolo_root = Path(run.yolo_root) if run.yolo_root else None
            for row in yolo_rows:
                path: Path = row["path"]
                rel = row["source_path"]
                asset, action = _hardlink_asset(
                    db,
                    project_id=run.project_id,
                    path=path,
                    filename=row["filename"],
                    source_path=rel,
                    source_root=run.yolo_root or "",
                    library=None,
                    library_visible=False,
                    media_kind="image",
                    store=store,
                    backend=backend,
                    created_by=run.created_by,
                )
                stats[action] = int(stats.get(action, 0)) + 1
                existed = db.get(DatasetAsset, (ds.id, asset.id))
                _replace_dataset_member_by_source(
                    db,
                    dataset_id=ds.id,
                    source_path=rel,
                    new_asset=asset,
                    split=row["split"],
                    assignee=assignee,
                    actor_user_id=run.created_by,
                )
                if existed is None:
                    stats["membersAdded"] = int(stats["membersAdded"]) + 1
                items: list[dict[str, Any]] = []
                iw = asset.width
                ih = asset.height
                if (not iw or not ih) and yolo_root:
                    size = _image_size_file(path)
                    if size:
                        iw, ih = size
                        if not asset.width:
                            asset.width = iw
                            asset.height = ih
                label_text = row.get("label_text") or ""
                if label_text:
                    if not iw or not ih:
                        raise ValidationAppError(
                            f"无法读取图像尺寸以解析标签: {rel}"
                        )
                    for line_no, raw_line in enumerate(
                        label_text.splitlines(), start=1
                    ):
                        line = raw_line.strip()
                        if not line or line.startswith("#"):
                            continue
                        items.append(
                            decode_yolo_line(
                                profile,
                                line.split(),
                                int(iw),
                                int(ih),
                                class_ids=class_ids,
                                kpt_count=kpt_count,
                                source=f"{rel}:{line_no}",
                            )
                        )
                shapes = {"format": "xyxy_abs", "items": items}
                ann = db.scalar(
                    select(Annotation).where(
                        Annotation.dataset_id == ds.id,
                        Annotation.asset_id == asset.id,
                    )
                )
                if ann is None:
                    db.add(
                        Annotation(
                            dataset_id=ds.id,
                            asset_id=asset.id,
                            shapes=shapes,
                            status="ready",
                            updated_by=run.created_by,
                        )
                    )
                else:
                    ann.shapes = shapes
                    ann.status = "ready"
                    ann.updated_by = run.created_by
                stats["annotated"] = int(stats["annotated"]) + 1
                done += 1
                _touch_progress(db, run=run, job=job, done=done, total=total, stats=stats)

        run.status = "succeeded"
        run.stats = stats
        run.error_message = None
        if job is not None:
            job.progress = 1.0
            job.result = stats
        db.commit()
        logger.info("ingest_done ingest_id=%s stats=%s", ingest_id, stats)
        return {"ingestId": str(ingest_id), "status": "succeeded", "stats": stats}
    except Exception as e:
        db.rollback()
        run = db.get(IngestRun, ingest_id)
        if run is not None:
            run.status = "failed"
            run.error_message = str(e)[:4000]
            run.updated_at = datetime.now(timezone.utc)
            db.commit()
        logger.exception("ingest_failed ingest_id=%s", ingest_id)
        raise
    finally:
        db.close()
