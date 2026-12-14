"""导入 Ultralytics Platform NDJSON → 数据集成员与标注（异步 Job）。"""

from __future__ import annotations

import json
import mimetypes
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.request import Request, urlopen
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.core.errors import ForbiddenError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.models.annotation import Annotation
from app.models.asset import Asset
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.models.dataset_import import DatasetImport
from app.services.assets import _sha256, _storage_key
from app.services.assignment import default_owner_assignee_id
from app.services.export_yolo import PROFILE_SHAPE_TYPE, image_size_from_bytes
from app.services.import_yolo import (
    ImportProfile,
    _ensure_profile_annotation_type,
    decode_yolo_line,
    normalize_import_profile,
)
from app.services.project_classes import ensure_classes_from_names
from app.storage.factory import get_blob_store, get_default_write_backend

logger = get_logger("labeltrace.import_ndjson")

_ANN_KEY: dict[str, str] = {
    "detect": "boxes",
    "segment": "segments",
    "obb": "obb",
    "pose": "pose",
    "classify": "classification",
}
_SPLITS = frozenset({"train", "val", "test"})
_MAX_IMAGE_BYTES = 40 * 1024 * 1024
_MAX_IMAGES = 5000
_DOWNLOAD_TIMEOUT_S = 60


@dataclass
class NdjsonImageRec:
    file: str
    url: str
    width: int | None
    height: int | None
    split: str
    annotations: dict[str, Any]
    line_no: int


@dataclass
class NdjsonPackage:
    task: ImportProfile
    name: str | None
    classes: list[str]
    images: list[NdjsonImageRec]
    kpt_count: int | None = None
    class_colors: list[str] = field(default_factory=list)


def _ordered_class_names(raw: Any) -> list[str]:
    if not isinstance(raw, dict) or not raw:
        raise ValidationAppError("NDJSON dataset 行缺少 class_names")
    pairs: list[tuple[int, str]] = []
    for k, v in raw.items():
        try:
            idx = int(k)
        except (TypeError, ValueError) as exc:
            raise ValidationAppError(f"class_names 键须为数字: {k!r}") from exc
        name = str(v or "").strip()
        if not name:
            raise ValidationAppError(f"class_names[{k}] 为空")
        pairs.append((idx, name))
    pairs.sort(key=lambda x: x[0])
    # 允许非从 0 连续，但导入下标按键值映射
    return [n for _, n in pairs]


def _class_id_index_map(raw: Any) -> dict[int, str]:
    """YOLO cls 下标 → 类名（按 class_names 键）。"""
    if not isinstance(raw, dict):
        return {}
    out: dict[int, str] = {}
    for k, v in raw.items():
        out[int(k)] = str(v).strip()
    return out


def parse_ndjson_bytes(raw: bytes) -> NdjsonPackage:
    text = raw.decode("utf-8-sig")
    lines = [ln for ln in text.splitlines() if ln.strip()]
    if not lines:
        raise ValidationAppError("NDJSON 为空")

    try:
        header = json.loads(lines[0])
    except json.JSONDecodeError as exc:
        raise ValidationAppError(f"NDJSON 首行不是合法 JSON: {exc}") from exc
    if not isinstance(header, dict) or header.get("type") != "dataset":
        raise ValidationAppError("NDJSON 首行须为 type=dataset")
    task = normalize_import_profile(header.get("task"))
    classes = _ordered_class_names(header.get("class_names"))
    name = str(header.get("name") or "").strip() or None
    kpt_count: int | None = None
    ks = header.get("kpt_shape")
    if isinstance(ks, (list, tuple)) and len(ks) >= 1:
        try:
            kpt_count = int(ks[0])
        except (TypeError, ValueError):
            kpt_count = None

    images: list[NdjsonImageRec] = []
    for i, line in enumerate(lines[1:], start=2):
        try:
            obj = json.loads(line)
        except json.JSONDecodeError as exc:
            raise ValidationAppError(f"第 {i} 行 JSON 无效: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValidationAppError(f"第 {i} 行须为 JSON 对象")
        typ = obj.get("type")
        if typ != "image":
            raise ValidationAppError(f"第 {i} 行 type 须为 image，收到 {typ!r}")
        file_name = str(obj.get("file") or "").strip()
        url = str(obj.get("url") or "").strip()
        if not file_name:
            raise ValidationAppError(f"第 {i} 行缺少 file")
        if not url:
            raise ValidationAppError(f"第 {i} 行缺少 url（{file_name}）")
        if not (url.startswith("https://") or url.startswith("http://")):
            raise ValidationAppError(f"第 {i} 行 url 仅支持 http(s): {file_name}")
        split = str(obj.get("split") or "train").strip().lower()
        if split not in _SPLITS:
            raise ValidationAppError(f"第 {i} 行 split 非法: {split}")
        w = obj.get("width")
        h = obj.get("height")
        width = int(w) if w is not None else None
        height = int(h) if h is not None else None
        ann = obj.get("annotations")
        if ann is None:
            ann = {}
        if not isinstance(ann, dict):
            raise ValidationAppError(f"第 {i} 行 annotations 须为对象")
        images.append(
            NdjsonImageRec(
                file=file_name,
                url=url,
                width=width,
                height=height,
                split=split,
                annotations=ann,
                line_no=i,
            )
        )
        if len(images) > _MAX_IMAGES:
            raise ValidationAppError(f"图片过多（>{_MAX_IMAGES}），请拆分后导入")

    if not images:
        raise ValidationAppError("NDJSON 无 image 行")

    # pose：无 kpt_shape 时从首条推断
    if task == "pose" and kpt_count is None:
        for rec in images:
            poses = rec.annotations.get("pose")
            if isinstance(poses, list) and poses:
                row0 = poses[0]
                if isinstance(row0, (list, tuple)) and len(row0) >= 5:
                    rem = len(row0) - 5
                    if rem % 3 == 0 and rem > 0:
                        kpt_count = rem // 3
                        break

    return NdjsonPackage(
        task=task,
        name=name,
        classes=classes,
        images=images,
        kpt_count=kpt_count,
    )


def peek_ndjson_task(raw: bytes) -> ImportProfile:
    pkg = parse_ndjson_bytes(raw)
    return pkg.task


def download_image_url(url: str, *, file_hint: str) -> bytes:
    req = Request(url, headers={"User-Agent": "LabelTrace-ndjson-import/1.0"})
    try:
        with urlopen(req, timeout=_DOWNLOAD_TIMEOUT_S) as resp:
            chunks: list[bytes] = []
            total = 0
            while True:
                block = resp.read(256 * 1024)
                if not block:
                    break
                total += len(block)
                if total > _MAX_IMAGE_BYTES:
                    raise ValidationAppError(
                        f"图片过大（>{_MAX_IMAGE_BYTES} 字节）: {file_hint}"
                    )
                chunks.append(block)
            data = b"".join(chunks)
    except HTTPError as exc:
        raise ValidationAppError(
            f"下载失败 HTTP {exc.code}: {file_hint}"
        ) from exc
    except URLError as exc:
        raise ValidationAppError(f"下载失败: {file_hint}（{exc.reason}）") from exc
    except TimeoutError as exc:
        raise ValidationAppError(f"下载超时: {file_hint}") from exc
    if not data:
        raise ValidationAppError(f"下载为空: {file_hint}")
    return data


def _parts_from_row(row: Any) -> list[str]:
    if not isinstance(row, (list, tuple)):
        raise ValidationAppError("注解项须为数组")
    return [str(x) for x in row]


def create_ndjson_import(
    db: Session,
    *,
    project_id: UUID,
    package_name: str,
    ndjson_bytes: bytes,
    user_id: str,
    dataset_name: str | None,
    dataset_id: UUID | None,
    enqueue_job,
    profile: str | None = None,
) -> DatasetImport:
    from app.auth.deps import OWNER_ROLES, get_membership, has_any_role
    from app.models.project import Project

    if db.get(Project, project_id) is None:
        raise NotFoundError("项目不存在")
    m = get_membership(db, project_id, user_id)
    if m is None or not has_any_role(m, OWNER_ROLES):
        raise ForbiddenError("仅负责人可导入数据集")
    if not ndjson_bytes:
        raise ValidationAppError("上传文件为空")

    pkg = parse_ndjson_bytes(ndjson_bytes)
    if profile is not None and str(profile).strip():
        explicit = normalize_import_profile(profile)
        if explicit != pkg.task:
            raise ValidationAppError(
                f"所选任务类型 {explicit} 与 NDJSON task={pkg.task} 不一致"
            )
    task = pkg.task
    shape_type = PROFILE_SHAPE_TYPE[task]

    ds: Dataset | None = None
    if dataset_id is not None:
        ds = db.get(Dataset, dataset_id)
        if ds is None or ds.project_id != project_id:
            raise NotFoundError("数据集不存在")
        cnt = int(
            db.scalar(
                select(func.count())
                .select_from(DatasetAsset)
                .where(DatasetAsset.dataset_id == ds.id)
            )
            or 0
        )
        _ensure_profile_annotation_type(ds, task)
        if cnt == 0:
            ensure_classes_from_names(db, ds.id, pkg.classes, replace_enabled=True)
    else:
        name = (dataset_name or "").strip() or pkg.name or "imported-ndjson"
        ds = Dataset(
            project_id=project_id,
            name=name,
            enabled_annotation_types=[shape_type],
            created_by=user_id,
        )
        db.add(ds)
        db.flush()
        ensure_classes_from_names(db, ds.id, pkg.classes, replace_enabled=True)

    imp = DatasetImport(
        project_id=project_id,
        dataset_id=ds.id,
        package_name=(package_name or "dataset.ndjson").strip()
        or "dataset.ndjson",
        status="pending",
        stats={
            "profile": task,
            "format": "ndjson",
            "imageCount": len(pkg.images),
        },
        created_by=user_id,
    )
    db.add(imp)
    db.flush()

    backend = get_default_write_backend()
    key = f"proj/{project_id}/imports/{imp.id}.ndjson"
    get_blob_store(backend).put(
        key, ndjson_bytes, content_type="application/x-ndjson"
    )
    imp.storage_backend = backend
    imp.storage_key = key

    job = enqueue_job(
        db,
        "ndjson_import",
        {"import_id": str(imp.id)},
        project_id=project_id,
        created_by=user_id,
    )
    imp.job_id = job.id
    db.commit()
    db.refresh(imp)
    logger.info(
        "ndjson_import_created import_id=%s dataset_id=%s job_id=%s task=%s images=%s",
        imp.id,
        ds.id,
        job.id,
        task,
        len(pkg.images),
    )
    return imp


def run_ndjson_import(import_id: UUID) -> dict[str, Any]:
    """Job handler：下载图像并写入；下载期间不持有 DB 连接。"""
    db = SessionLocal()
    try:
        imp = db.get(DatasetImport, import_id)
        if imp is None:
            raise NotFoundError("导入记录不存在")
        if not imp.storage_key or not imp.storage_backend:
            raise ValidationAppError("导入包文件缺失")
        imp.status = "running"
        db.commit()
        project_id = imp.project_id
        dataset_id = imp.dataset_id
        created_by = imp.created_by
        package_name = imp.package_name
        store = get_blob_store(imp.storage_backend)
        if not store.exists(imp.storage_key):
            raise ValidationAppError("导入包对象不存在")
        ndjson_bytes = b"".join(store.get(imp.storage_key))
    finally:
        db.close()

    # 先完整解析（不含下载）
    # 保留原始 header 以便 cls 下标映射
    text = ndjson_bytes.decode("utf-8-sig")
    header = json.loads(next(ln for ln in text.splitlines() if ln.strip()))
    cls_index_to_name = _class_id_index_map(header.get("class_names"))
    pkg = parse_ndjson_bytes(ndjson_bytes)
    task = pkg.task

    if dataset_id is None:
        raise ValidationAppError("目标数据集不存在")

    # 准备类别与成员写入上下文
    db = SessionLocal()
    try:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise ValidationAppError("目标数据集不存在")
        member_count = int(
            db.scalar(
                select(func.count())
                .select_from(DatasetAsset)
                .where(DatasetAsset.dataset_id == ds.id)
            )
            or 0
        )
        class_ids = ensure_classes_from_names(
            db,
            ds.id,
            pkg.classes,
            replace_enabled=member_count == 0,
        )
        name_to_id = {
            name: cid for name, cid in zip(pkg.classes, class_ids, strict=True)
        }
        _ensure_profile_annotation_type(ds, task)
        default_assignee = default_owner_assignee_id(db, project_id, created_by)
        db.commit()
    except Exception:
        db.rollback()
        _mark_failed(import_id, db)
        raise
    finally:
        db.close()

    created = 0
    reused = 0
    annotated = 0
    write_backend = get_default_write_backend()
    write_store = get_blob_store(write_backend)

    try:
        for rec in pkg.images:
            data = download_image_url(rec.url, file_hint=rec.file)
            digest = _sha256(data)
            size = image_size_from_bytes(data)
            w, h = size if size else (rec.width, rec.height)
            if rec.width and rec.height:
                w, h = rec.width, rec.height
            mime = mimetypes.guess_type(rec.file)[0] or "application/octet-stream"

            db = SessionLocal()
            try:
                existing = db.scalar(
                    select(Asset).where(
                        Asset.project_id == project_id,
                        Asset.content_hash == digest,
                        Asset.media_kind == "image",
                    )
                )
                if existing is not None:
                    asset = existing
                    reused += 1
                    if (not asset.width or not asset.height) and w and h:
                        asset.width = w
                        asset.height = h
                else:
                    ext = PurePosixPath(rec.file).suffix.lower() or ".jpg"
                    key = _storage_key(project_id, digest, ext)
                    if not write_store.exists(key):
                        write_store.put(key, data, content_type=mime)
                    asset = Asset(
                        project_id=project_id,
                        media_kind="image",
                        library_id=None,
                        library_visible=False,
                        origin="import",
                        import_id=import_id,
                        content_hash=digest,
                        storage_backend=write_backend,
                        storage_key=key,
                        filename=rec.file,
                        source_path=rec.url.split("?", 1)[0][:512],
                        width=w,
                        height=h,
                        mime=mime,
                        created_by=created_by,
                    )
                    db.add(asset)
                    db.flush()
                    created += 1

                from app.services.assignment import apply_assignee

                member = db.get(DatasetAsset, (dataset_id, asset.id))
                if member is None:
                    row = DatasetAsset(
                        dataset_id=dataset_id,
                        asset_id=asset.id,
                        split=rec.split,
                    )
                    apply_assignee(
                        row,
                        assignee_user_id=default_assignee,
                        actor_user_id=created_by,
                    )
                    db.add(row)
                else:
                    member.split = rec.split

                iw = asset.width or w
                ih = asset.height or h
                if task != "classify" and (not iw or not ih):
                    raise ValidationAppError(f"无法取得图像尺寸: {rec.file}")
                shapes = {
                    "format": "xyxy_abs",
                    "items": _items_for_image_indexed(
                        task=task,
                        rec=rec,
                        class_ids_by_index=_class_ids_by_yolo_index(
                            cls_index_to_name, name_to_id
                        ),
                        name_to_id=name_to_id,
                        cls_index_to_name=cls_index_to_name,
                        width=int(iw or 1),
                        height=int(ih or 1),
                        kpt_count=pkg.kpt_count,
                    ),
                }
                ann = db.scalar(
                    select(Annotation).where(
                        Annotation.dataset_id == dataset_id,
                        Annotation.asset_id == asset.id,
                    )
                )
                if ann is None:
                    db.add(
                        Annotation(
                            dataset_id=dataset_id,
                            asset_id=asset.id,
                            shapes=shapes,
                            status="ready",
                            updated_by=created_by,
                        )
                    )
                else:
                    ann.shapes = shapes
                    ann.status = "ready"
                    ann.updated_by = created_by
                annotated += 1
                db.commit()
            except Exception:
                db.rollback()
                raise
            finally:
                db.close()
    except Exception as e:
        db = SessionLocal()
        try:
            imp = db.get(DatasetImport, import_id)
            if imp is not None:
                imp.status = "failed"
                imp.error_message = str(e)[:2000]
                db.commit()
        finally:
            db.close()
        logger.exception("ndjson_import_failed import_id=%s", import_id)
        raise

    stats = {
        "images": len(pkg.images),
        "created": created,
        "reused": reused,
        "annotated": annotated,
        "classes": pkg.classes,
        "packageName": package_name,
        "profile": task,
        "format": "ndjson",
    }
    db = SessionLocal()
    try:
        imp = db.get(DatasetImport, import_id)
        if imp is None:
            raise NotFoundError("导入记录不存在")
        imp.status = "succeeded"
        imp.stats = stats
        imp.error_message = None
        db.commit()
    finally:
        db.close()

    logger.info(
        "ndjson_import_done import_id=%s dataset_id=%s task=%s images=%s created=%s reused=%s",
        import_id,
        dataset_id,
        task,
        len(pkg.images),
        created,
        reused,
    )
    return {
        "importId": str(import_id),
        "datasetId": str(dataset_id),
        "status": "succeeded",
        "stats": stats,
    }


def _class_ids_by_yolo_index(
    cls_index_to_name: dict[int, str], name_to_id: dict[str, str]
) -> list[str]:
    """构造可按下标索引的 class_ids：长度 = max_index+1，空位填占位。"""
    if not cls_index_to_name:
        return []
    max_i = max(cls_index_to_name)
    out: list[str] = [""] * (max_i + 1)
    for idx, name in cls_index_to_name.items():
        cid = name_to_id.get(name)
        if cid:
            out[idx] = cid
    return out


def _items_for_image_indexed(
    *,
    task: ImportProfile,
    rec: NdjsonImageRec,
    class_ids_by_index: list[str],
    name_to_id: dict[str, str],
    cls_index_to_name: dict[int, str],
    width: int,
    height: int,
    kpt_count: int | None,
) -> list[dict[str, Any]]:
    key = _ANN_KEY[task]
    raw_list = rec.annotations.get(key)
    if raw_list is None:
        return []
    if not isinstance(raw_list, list):
        raise ValidationAppError(
            f"第 {rec.line_no} 行 annotations.{key} 须为数组（{rec.file}）"
        )
    if task == "classify":
        items: list[dict[str, Any]] = []
        for j, entry in enumerate(raw_list):
            try:
                idx = int(entry)
            except (TypeError, ValueError) as exc:
                raise ValidationAppError(
                    f"classification 非法（{rec.file}:{j}）"
                ) from exc
            cname = cls_index_to_name.get(idx)
            if cname is None or cname not in name_to_id:
                raise ValidationAppError(
                    f"classification 下标 {idx} 不在 class_names（{rec.file}）"
                )
            items.append(
                {"type": "classification", "classId": name_to_id[cname]}
            )
        return items

    items = []
    for j, row in enumerate(raw_list):
        parts = _parts_from_row(row)
        if not parts:
            raise ValidationAppError(f"空注解（{rec.file}:{key}[{j}]）")
        try:
            cls_i = int(float(parts[0]))
        except ValueError as exc:
            raise ValidationAppError(
                f"类别下标非法（{rec.file}:{key}[{j}]）"
            ) from exc
        if cls_i < 0 or cls_i >= len(class_ids_by_index) or not class_ids_by_index[cls_i]:
            raise ValidationAppError(
                f"类别下标 {cls_i} 越界（{rec.file}:{key}[{j}]）"
            )
        items.append(
            decode_yolo_line(
                task,
                parts,
                width,
                height,
                class_ids=class_ids_by_index,
                kpt_count=kpt_count,
                source=f"{rec.file}:{key}[{j}]",
            )
        )
    return items


def _mark_failed(import_id: UUID, db: Session) -> None:
    try:
        imp = db.get(DatasetImport, import_id)
        if imp is not None:
            imp.status = "failed"
            db.commit()
    except Exception:
        db.rollback()
        logger.exception("ndjson_mark_failed_error import_id=%s", import_id)
