"""导入 YOLO zip（detect/segment/obb/pose/classify）→ 数据集成员与标注。"""

from __future__ import annotations

import io
import math
import mimetypes
import re
import zipfile
from dataclasses import dataclass, field
from pathlib import PurePosixPath
from typing import Any, Literal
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
from app.services.export_yolo import (
    PROFILE_SHAPE_TYPE,
    image_size_from_bytes,
)
from app.services.project_classes import ensure_classes_from_names
from app.storage.factory import get_blob_store, get_default_write_backend

logger = get_logger("labeltrace.import_yolo")

_IMAGE_EXTS = {".jpg", ".jpeg", ".png", ".webp", ".bmp", ".gif"}
_SPLITS = ("train", "val", "test")
_RESERVED_CLASS_DIRS = frozenset({"images", "labels"})
_UNLABELED_DIR = "_unlabeled"
_SAFE_CLASS_RE = re.compile(r"[^A-Za-z0-9._-]+")

ImportProfile = Literal["detect", "segment", "obb", "pose", "classify"]
VALID_IMPORT_PROFILES: frozenset[str] = frozenset(
    {"detect", "segment", "obb", "pose", "classify"}
)
ImportLayout = Literal["detect", "classify"]


@dataclass
class ParsedImage:
    split: str
    source_path: str
    filename: str
    stem: str
    data: bytes
    label_text: str | None = None  # detect 系：None=无文件；""=空负样本
    class_names: list[str] = field(default_factory=list)  # classify：已解析类名；空=无标签


@dataclass
class ParsedPackage:
    classes: list[str]
    images: list[ParsedImage]
    task_hint: str | None
    kpt_count: int | None
    layout: ImportLayout = "detect"


def normalize_import_profile(raw: Any) -> ImportProfile:
    p = str(raw or "detect").strip().lower()
    if p not in VALID_IMPORT_PROFILES:
        raise ValidationAppError(
            f"未知导入任务类型: {raw}（可选: {', '.join(sorted(VALID_IMPORT_PROFILES))}）"
        )
    return p  # type: ignore[return-value]


def _norm_zip_path(name: str) -> str:
    return name.replace("\\", "/").lstrip("/")


def parse_data_yaml_names(text: str) -> list[str]:
    """解析常见 YOLO data.yaml 的 names（无 PyYAML 依赖）。"""
    # names: [a, b] 或 names: ['a', "b"]
    m = re.search(
        r"^names\s*:\s*\[([^\]]*)\]",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    if m:
        inner = m.group(1).strip()
        if not inner:
            return []
        parts = re.findall(r"""(['"])(.*?)\1|([^,\s]+)""", inner)
        out: list[str] = []
        for q, quoted, bare in parts:
            name = quoted if q else bare
            name = name.strip()
            if name:
                out.append(name)
        if out:
            return out

    # names:\n  0: xx\n  1: yy  或  - xx
    block = re.search(
        r"^names\s*:\s*\n((?:[ \t]+.+\n?)*)",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    if block:
        lines = block.group(1).splitlines()
        indexed: dict[int, str] = {}
        listed: list[str] = []
        for line in lines:
            s = line.strip()
            if not s or s.startswith("#"):
                continue
            m_idx = re.match(
                r"""^(\d+)\s*:\s*['"]?(.+?)['"]?\s*$""",
                s,
            )
            if m_idx:
                indexed[int(m_idx.group(1))] = m_idx.group(2).strip()
                continue
            m_list = re.match(r"""^-\s*['"]?(.+?)['"]?\s*$""", s)
            if m_list:
                listed.append(m_list.group(1).strip())
        if indexed:
            return [indexed[i] for i in sorted(indexed)]
        if listed:
            return listed

    raise ValidationAppError("data.yaml 缺少可解析的 names")


def parse_data_yaml_task(text: str) -> str | None:
    m = re.search(
        r"^task\s*:\s*['\"]?([A-Za-z_]+)['\"]?\s*$",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    if not m:
        return None
    return m.group(1).strip().lower()


def parse_data_yaml_kpt_shape(text: str) -> int | None:
    """解析 kpt_shape: [N, 3] → N。"""
    m = re.search(
        r"^kpt_shape\s*:\s*\[\s*(\d+)\s*,\s*\d+\s*\]",
        text,
        flags=re.MULTILINE | re.IGNORECASE,
    )
    if not m:
        return None
    n = int(m.group(1))
    return n if n > 0 else None


def resolve_import_profile(
    *,
    explicit: str | None,
    yaml_task: str | None,
    layout_hint: ImportLayout | None = None,
) -> ImportProfile:
    if explicit is not None and str(explicit).strip():
        return normalize_import_profile(explicit)
    if yaml_task and yaml_task in VALID_IMPORT_PROFILES:
        return normalize_import_profile(yaml_task)
    # 未显式指定且 yaml 无 task 时，按 ImageFolder 形态推断 classify
    if layout_hint == "classify":
        return "classify"
    return "detect"


def _safe_class_folder(name: str) -> str:
    cleaned = _SAFE_CLASS_RE.sub("_", str(name or "class")).strip("._")
    return (cleaned or "class")[:64]


def _folder_to_class_name(folder: str, classes: list[str]) -> str | None:
    """类目录 → data.yaml 类名；`_unlabeled` → None；未知目录保留原名。"""
    if folder == _UNLABELED_DIR:
        return None
    if folder in classes:
        return folder
    matches = [c for c in classes if _safe_class_folder(c) == folder]
    if len(matches) == 1:
        return matches[0]
    if len(matches) > 1:
        raise ValidationAppError(
            f"类目录 {folder!r} 对应多个 names（安全化冲突），请改用唯一 ASCII 目录名"
        )
    return folder


def yolo_line_to_xyxy(
    parts: list[str],
    width: int,
    height: int,
    *,
    class_ids: list[str],
) -> dict[str, Any] | None:
    # 严格 5 列：多出的字段视为任务类型不符（如 segment/pose），不得截断冒充框
    if len(parts) != 5 or width <= 0 or height <= 0:
        return None
    try:
        cls_idx = int(float(parts[0]))
        cx, cy, nw, nh = (
            float(parts[1]),
            float(parts[2]),
            float(parts[3]),
            float(parts[4]),
        )
    except ValueError:
        return None
    if cls_idx < 0 or cls_idx >= len(class_ids):
        return None
    bw = nw * width
    bh = nh * height
    x1 = (cx * width) - bw / 2.0
    y1 = (cy * height) - bh / 2.0
    x2 = x1 + bw
    y2 = y1 + bh
    x1 = max(0.0, min(float(width), x1))
    y1 = max(0.0, min(float(height), y1))
    x2 = max(0.0, min(float(width), x2))
    y2 = max(0.0, min(float(height), y2))
    if x2 <= x1 or y2 <= y1:
        return None
    return {
        "type": "rect",
        "classId": class_ids[cls_idx],
        "bbox": [x1, y1, x2, y2],
    }


def yolo_line_to_polygon(
    parts: list[str],
    width: int,
    height: int,
    *,
    class_ids: list[str],
) -> dict[str, Any] | None:
    # cls + at least 3 points (6 floats)
    if len(parts) < 7 or width <= 0 or height <= 0:
        return None
    if (len(parts) - 1) % 2 != 0:
        return None
    try:
        cls_idx = int(float(parts[0]))
    except ValueError:
        return None
    if cls_idx < 0 or cls_idx >= len(class_ids):
        return None
    points: list[list[float]] = []
    try:
        for i in range(1, len(parts), 2):
            x = float(parts[i]) * width
            y = float(parts[i + 1]) * height
            x = max(0.0, min(float(width), x))
            y = max(0.0, min(float(height), y))
            points.append([x, y])
    except (ValueError, IndexError):
        return None
    if len(points) < 3:
        return None
    return {
        "type": "polygon",
        "classId": class_ids[cls_idx],
        "points": points,
    }


def yolo_line_to_obb(
    parts: list[str],
    width: int,
    height: int,
    *,
    class_ids: list[str],
) -> dict[str, Any] | None:
    # 严格 cls + 8 归一化角点
    if len(parts) != 9 or width <= 0 or height <= 0:
        return None
    try:
        cls_idx = int(float(parts[0]))
        coords = [float(p) for p in parts[1:9]]
    except ValueError:
        return None
    if cls_idx < 0 or cls_idx >= len(class_ids):
        return None
    pts = [
        (coords[0] * width, coords[1] * height),
        (coords[2] * width, coords[3] * height),
        (coords[4] * width, coords[5] * height),
        (coords[6] * width, coords[7] * height),
    ]
    cx = sum(p[0] for p in pts) / 4.0
    cy = sum(p[1] for p in pts) / 4.0
    dx = pts[1][0] - pts[0][0]
    dy = pts[1][1] - pts[0][1]
    bw = math.hypot(dx, dy)
    # adjacent edge: prefer 0→3 (export order); fallback 0→2 if nearly collinear
    dx2 = pts[3][0] - pts[0][0]
    dy2 = pts[3][1] - pts[0][1]
    bh = math.hypot(dx2, dy2)
    if bh < 1e-6:
        dx2 = pts[2][0] - pts[1][0]
        dy2 = pts[2][1] - pts[1][1]
        bh = math.hypot(dx2, dy2)
    if bw <= 0 or bh <= 0:
        return None
    angle = math.degrees(math.atan2(dy, dx))
    return {
        "type": "obb",
        "classId": class_ids[cls_idx],
        "cx": cx,
        "cy": cy,
        "w": bw,
        "h": bh,
        "angle": angle,
    }


def yolo_line_to_keypoint(
    parts: list[str],
    width: int,
    height: int,
    *,
    class_ids: list[str],
    kpt_count: int | None,
) -> dict[str, Any] | None:
    # cls cx cy w h + (x y v)*N；有 kpt_shape 时列数必须精确匹配
    if width <= 0 or height <= 0:
        return None
    if len(parts) < 8:
        return None
    try:
        cls_idx = int(float(parts[0]))
        # bbox 头 4 个数须可解析（即使最终不写入 keypoint shape 的 bbox）
        float(parts[1])
        float(parts[2])
        float(parts[3])
        float(parts[4])
    except ValueError:
        return None
    if cls_idx < 0 or cls_idx >= len(class_ids):
        return None
    rest = parts[5:]
    if len(rest) % 3 != 0:
        return None
    inferred = len(rest) // 3
    if kpt_count and kpt_count > 0:
        if inferred != kpt_count:
            return None
        n = kpt_count
    else:
        n = inferred
    if n <= 0:
        return None
    points: list[dict[str, Any]] = []
    try:
        for i in range(n):
            base = i * 3
            x = float(rest[base]) * width
            y = float(rest[base + 1]) * height
            v = int(float(rest[base + 2]))
            if v not in (0, 1, 2):
                return None
            x = max(0.0, min(float(width), x))
            y = max(0.0, min(float(height), y))
            if v == 0:
                continue
            points.append({"x": x, "y": y, "v": v})
    except (ValueError, IndexError):
        return None
    return {
        "type": "keypoint",
        "classId": class_ids[cls_idx],
        "points": points,
    }


def decode_yolo_line(
    profile: ImportProfile,
    parts: list[str],
    width: int,
    height: int,
    *,
    class_ids: list[str],
    kpt_count: int | None = None,
    source: str | None = None,
) -> dict[str, Any]:
    """按任务类型解析一行 label；失败则抛 ValidationAppError（导入/加载须停）。"""
    if profile == "detect":
        shape = yolo_line_to_xyxy(parts, width, height, class_ids=class_ids)
    elif profile == "segment":
        shape = yolo_line_to_polygon(parts, width, height, class_ids=class_ids)
    elif profile == "obb":
        shape = yolo_line_to_obb(parts, width, height, class_ids=class_ids)
    elif profile == "pose":
        shape = yolo_line_to_keypoint(
            parts, width, height, class_ids=class_ids, kpt_count=kpt_count
        )
    else:
        shape = None
    if shape is not None:
        return shape
    preview = " ".join(parts)
    if len(preview) > 120:
        preview = preview[:117] + "..."
    where = f"（{source}）" if source else ""
    raise ValidationAppError(
        f"任务类型 {profile} 无法解析标签行{where}: {preview}"
    )


def _find_data_yaml(names: list[str]) -> str | None:
    candidates = [n for n in names if _norm_zip_path(n).lower().endswith("data.yaml")]
    if not candidates:
        return None
    candidates.sort(key=lambda n: (_norm_zip_path(n).count("/"), len(n)))
    return candidates[0]


def _infer_split_and_role(path: str) -> tuple[str | None, str | None, str]:
    """返回 (split|None, 'images'|'labels'|None, filename)。"""
    p = PurePosixPath(_norm_zip_path(path))
    parts = [x.lower() for x in p.parts]
    filename = p.name
    split: str | None = None
    for s in _SPLITS:
        if s in parts:
            split = s
            break
    role: str | None = None
    if "images" in parts:
        role = "images"
    elif "labels" in parts:
        role = "labels"
    return split, role, filename


def _infer_classify_parts(
    path: str,
) -> tuple[str | None, str | None, str]:
    """ImageFolder：返回 (split, class_folder, filename)。

    支持 `split/class/file` 与 `split/class/images/file`（与导出 / Ultralytics 一致）。
    """
    p = PurePosixPath(_norm_zip_path(path))
    parts = list(p.parts)
    if len(parts) < 3:
        return None, None, p.name
    lower = [x.lower() for x in parts]
    split_idx = next((i for i, x in enumerate(lower) if x in _SPLITS), None)
    if split_idx is None or split_idx + 2 >= len(parts):
        return None, None, p.name
    split = lower[split_idx]
    class_folder = parts[split_idx + 1]
    if class_folder.lower() in _RESERVED_CLASS_DIRS:
        return None, None, p.name
    rest = parts[split_idx + 2 :]
    if len(rest) == 1:
        filename = rest[0]
    elif len(rest) == 2 and rest[0].lower() == "images":
        filename = rest[1]
    else:
        # 更深路径：取末段文件名，类目录仍为 split 后第一段
        filename = rest[-1]
    return split, class_folder, filename


def _parse_detect_images(
    zf: zipfile.ZipFile, names: list[str]
) -> list[ParsedImage]:
    labels: dict[tuple[str, str], str] = {}
    images_meta: list[tuple[str, str, str, str]] = []

    for name in names:
        path = _norm_zip_path(name)
        if path.lower().endswith("data.yaml"):
            continue
        split, role, filename = _infer_split_and_role(path)
        ext = PurePosixPath(filename).suffix.lower()
        stem = PurePosixPath(filename).stem
        if role == "labels" and ext == ".txt":
            key_split = split or "_"
            try:
                labels[(key_split, stem)] = zf.read(name).decode("utf-8")
            except UnicodeDecodeError:
                labels[(key_split, stem)] = ""
        elif role == "images" and ext in _IMAGE_EXTS:
            images_meta.append((split or "train", path, filename, stem))
        elif role is None and ext in _IMAGE_EXTS and "labels" not in path.lower():
            continue

    if not images_meta:
        for name in names:
            path = _norm_zip_path(name)
            ext = PurePosixPath(path).suffix.lower()
            if ext not in _IMAGE_EXTS:
                continue
            split, role, filename = _infer_split_and_role(path)
            if role == "labels":
                continue
            if role == "images" or any(
                f"/{s}/" in f"/{path.lower()}" for s in _SPLITS
            ):
                # 跳过 ImageFolder（split/class/file），避免误当 detect
                c_split, c_folder, _ = _infer_classify_parts(path)
                if c_split and c_folder:
                    continue
                stem = PurePosixPath(filename).stem
                images_meta.append((split or "train", path, filename, stem))

    path_to_member = {_norm_zip_path(n): n for n in names}
    parsed: list[ParsedImage] = []
    for split, path, filename, stem in images_meta:
        member = path_to_member.get(path)
        if member is None:
            continue
        data = zf.read(member)
        label_key = (split, stem)
        alt_key = ("_", stem)
        if label_key in labels:
            label_text: str | None = labels[label_key]
        elif alt_key in labels:
            label_text = labels[alt_key]
        else:
            label_text = ""
        parsed.append(
            ParsedImage(
                split=split if split in _SPLITS else "train",
                source_path=path,
                filename=filename,
                stem=stem,
                data=data,
                label_text=label_text,
            )
        )
    return parsed


def _parse_classify_images(
    zf: zipfile.ZipFile, names: list[str], classes: list[str]
) -> tuple[list[str], list[ParsedImage]]:
    """按 ImageFolder 解析；同 split+内容哈希合并多类目录。"""
    path_to_member = {_norm_zip_path(n): n for n in names}
    # (split, digest) → accumulator
    buckets: dict[tuple[str, str], ParsedImage] = {}
    extra_classes: list[str] = []

    for name in names:
        path = _norm_zip_path(name)
        if path.lower().endswith("data.yaml"):
            continue
        filename = PurePosixPath(path).name
        ext = PurePosixPath(filename).suffix.lower()
        if ext not in _IMAGE_EXTS:
            continue
        split, folder, fname = _infer_classify_parts(path)
        if not split or not folder:
            continue
        member = path_to_member.get(path)
        if member is None:
            continue
        data = zf.read(member)
        digest = _sha256(data)
        key = (split, digest)
        mapped = _folder_to_class_name(folder, classes)
        if mapped is not None and mapped not in classes and mapped not in extra_classes:
            extra_classes.append(mapped)

        existing = buckets.get(key)
        if existing is None:
            buckets[key] = ParsedImage(
                split=split,
                source_path=path,
                filename=fname,
                stem=PurePosixPath(fname).stem,
                data=data,
                label_text=None,
                class_names=[] if mapped is None else [mapped],
            )
        else:
            if mapped is not None and mapped not in existing.class_names:
                existing.class_names.append(mapped)

    merged_classes = [*classes, *extra_classes]
    return merged_classes, list(buckets.values())


def parse_yolo_zip(
    zip_bytes: bytes,
    *,
    force_layout: ImportLayout | None = None,
) -> ParsedPackage:
    """解析 YOLO zip；非法结构抛 ValidationAppError。

    force_layout: 强制 detect（images/labels）或 classify（ImageFolder）；
    None 时按 data.yaml task 与目录形态自动选择。
    """
    try:
        zf = zipfile.ZipFile(io.BytesIO(zip_bytes))
    except zipfile.BadZipFile as e:
        raise ValidationAppError("不是有效的 zip 文件") from e

    with zf:
        names = [
            n
            for n in zf.namelist()
            if not n.endswith("/") and not PurePosixPath(n).name.startswith(".")
        ]
        yaml_path = _find_data_yaml(names)
        if not yaml_path:
            raise ValidationAppError("缺少 data.yaml")
        try:
            yaml_text = zf.read(yaml_path).decode("utf-8")
        except UnicodeDecodeError as e:
            raise ValidationAppError("data.yaml 不是合法 UTF-8") from e
        classes = parse_data_yaml_names(yaml_text)
        if not classes:
            raise ValidationAppError("data.yaml names 为空")
        task_hint = parse_data_yaml_task(yaml_text)
        kpt_count = parse_data_yaml_kpt_shape(yaml_text)

        layout: ImportLayout
        if force_layout in ("detect", "classify"):
            layout = force_layout
        elif task_hint == "classify":
            layout = "classify"
        else:
            layout = "detect"

        if layout == "classify":
            classes, parsed = _parse_classify_images(zf, names, classes)
            if not parsed:
                raise ValidationAppError(
                    "未找到分类图像（期望 train|val|test/{className}/ 或 …/images/）"
                )
        else:
            parsed = _parse_detect_images(zf, names)
            if not parsed:
                # 用户未标 classify 但包是 ImageFolder：自动回落
                if force_layout is None:
                    classes, parsed = _parse_classify_images(zf, names, classes)
                    if parsed:
                        layout = "classify"
                if not parsed:
                    raise ValidationAppError(
                        "未找到图像（期望 train|val|test/images 或 images/）"
                    )

    if not parsed:
        raise ValidationAppError("zip 内没有可导入的图像")
    return ParsedPackage(
        classes=classes,
        images=parsed,
        task_hint=task_hint,
        kpt_count=kpt_count,
        layout=layout,
    )


def _ensure_classes(
    db: Session,
    dataset_id: UUID,
    classes: list[str],
    *,
    replace_enabled: bool = True,
) -> list[str]:
    """按 data.yaml 名字复用或新建项目类别，并启用。"""
    return ensure_classes_from_names(
        db, dataset_id, classes, replace_enabled=replace_enabled
    )


def _ensure_profile_annotation_type(ds: Dataset, profile: ImportProfile) -> str:
    shape_type = PROFILE_SHAPE_TYPE.get(profile, "rect")
    enabled = list(ds.enabled_annotation_types or [])
    if shape_type not in enabled:
        # 导入任务类型定义主类型：空集/新建用单类型；已有启用集则并入
        if not enabled:
            enabled = [shape_type]
        else:
            enabled = [*enabled, shape_type]
        ds.enabled_annotation_types = enabled
    return shape_type


def run_dataset_import(import_id: UUID) -> dict[str, Any]:
    db = SessionLocal()
    try:
        imp = db.get(DatasetImport, import_id)
        if imp is None:
            raise NotFoundError("导入记录不存在")
        if not imp.storage_key or not imp.storage_backend:
            raise ValidationAppError("导入包文件缺失")

        imp.status = "running"
        db.commit()

        store = get_blob_store(imp.storage_backend)
        if not store.exists(imp.storage_key):
            raise ValidationAppError("导入包对象不存在")
        zip_bytes = b"".join(store.get(imp.storage_key))

        peek = parse_yolo_zip(zip_bytes)
        profile = resolve_import_profile(
            explicit=(imp.stats or {}).get("profile"),
            yaml_task=peek.task_hint,
            layout_hint=peek.layout,
        )
        need_layout: ImportLayout = (
            "classify" if profile == "classify" else "detect"
        )
        pkg = (
            peek
            if peek.layout == need_layout
            else parse_yolo_zip(zip_bytes, force_layout=need_layout)
        )

        ds = db.get(Dataset, imp.dataset_id) if imp.dataset_id else None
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
        # 非空：合并启用类别；空集：按包内顺序替换启用列表
        class_ids = ensure_classes_from_names(
            db,
            ds.id,
            pkg.classes,
            replace_enabled=member_count == 0,
        )
        id_by_name = {
            name: cid for name, cid in zip(pkg.classes, class_ids, strict=True)
        }
        _ensure_profile_annotation_type(ds, profile)
        default_assignee = default_owner_assignee_id(
            db, ds.project_id, imp.created_by
        )

        created = 0
        reused = 0
        annotated = 0
        write_backend = get_default_write_backend()
        write_store = get_blob_store(write_backend)

        for img in pkg.images:
            digest = _sha256(img.data)
            existing = db.scalar(
                select(Asset).where(
                    Asset.project_id == imp.project_id,
                    Asset.content_hash == digest,
                    Asset.media_kind == "image",
                )
            )
            size = image_size_from_bytes(img.data)
            w, h = (size if size else (None, None))
            mime = mimetypes.guess_type(img.filename)[0] or "application/octet-stream"

            if existing is not None:
                asset = existing
                reused += 1
                if (not asset.width or not asset.height) and w and h:
                    asset.width = w
                    asset.height = h
            else:
                ext = PurePosixPath(img.filename).suffix.lower() or ".jpg"
                key = _storage_key(imp.project_id, digest, ext)
                if not write_store.exists(key):
                    write_store.put(key, img.data, content_type=mime)
                asset = Asset(
                    project_id=imp.project_id,
                    media_kind="image",
                    library_id=None,
                    library_visible=False,
                    origin="import",
                    import_id=imp.id,
                    content_hash=digest,
                    storage_backend=write_backend,
                    storage_key=key,
                    filename=img.filename,
                    source_path=img.source_path,
                    width=w,
                    height=h,
                    mime=mime,
                    created_by=imp.created_by,
                )
                db.add(asset)
                db.flush()
                created += 1

            from app.services.assignment import apply_assignee

            member = db.get(DatasetAsset, (ds.id, asset.id))
            if member is None:
                row = DatasetAsset(
                    dataset_id=ds.id,
                    asset_id=asset.id,
                    split=img.split,
                )
                apply_assignee(
                    row,
                    assignee_user_id=default_assignee,
                    actor_user_id=imp.created_by,
                )
                db.add(row)
            else:
                member.split = img.split

            items: list[dict[str, Any]] = []
            if profile == "classify":
                for cname in img.class_names:
                    cid = id_by_name.get(cname)
                    if cid is None:
                        raise ValidationAppError(
                            f"分类目录「{cname}」不在 data.yaml names 中"
                            f"（{img.source_path}）"
                        )
                    items.append({"type": "classification", "classId": cid})
            else:
                iw = asset.width or w
                ih = asset.height or h
                if img.label_text:
                    if not iw or not ih:
                        raise ValidationAppError(
                            f"无法读取图像尺寸以解析标签: {img.source_path}"
                        )
                    for line_no, raw_line in enumerate(
                        img.label_text.splitlines(), start=1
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
                                kpt_count=pkg.kpt_count,
                                source=f"{img.source_path}:{line_no}",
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
                        updated_by=imp.created_by,
                    )
                )
            else:
                ann.shapes = shapes
                ann.status = "ready"
                ann.updated_by = imp.created_by
            annotated += 1

        stats = {
            "images": len(pkg.images),
            "created": created,
            "reused": reused,
            "annotated": annotated,
            "classes": pkg.classes,
            "packageName": imp.package_name,
            "profile": profile,
        }
        imp.status = "succeeded"
        imp.stats = stats
        imp.error_message = None
        db.commit()
        logger.info(
            "dataset_import_done import_id=%s dataset_id=%s profile=%s images=%s created=%s reused=%s",
            import_id,
            ds.id,
            profile,
            len(pkg.images),
            created,
            reused,
        )
        return {
            "importId": str(imp.id),
            "datasetId": str(ds.id),
            "status": "succeeded",
            "stats": stats,
        }
    except Exception as e:
        db.rollback()
        imp = db.get(DatasetImport, import_id)
        if imp is not None:
            imp.status = "failed"
            imp.error_message = str(e)[:2000]
            db.commit()
        logger.exception("dataset_import_failed import_id=%s", import_id)
        raise
    finally:
        db.close()


def create_dataset_import(
    db: Session,
    *,
    project_id: UUID,
    package_name: str,
    zip_bytes: bytes,
    user_id: str,
    dataset_name: str | None,
    dataset_id: UUID | None,
    enqueue_job,
    profile: str | None = None,
) -> DatasetImport:
    """校验权限与目标集，落盘 zip，创建记录并入队。"""
    from app.auth.deps import OWNER_ROLES, get_membership, has_any_role
    from app.models.project import Project

    if db.get(Project, project_id) is None:
        raise NotFoundError("项目不存在")
    m = get_membership(db, project_id, user_id)
    if m is None or not has_any_role(m, OWNER_ROLES):
        raise ForbiddenError("仅负责人可导入数据集")

    if not zip_bytes:
        raise ValidationAppError("上传文件为空")
    if profile is None or not str(profile).strip():
        raise ValidationAppError("须指定任务类型（detect/segment/obb/pose/classify）")
    peek = parse_yolo_zip(zip_bytes)
    if not peek.images:
        raise ValidationAppError("包内无图像")
    resolved = resolve_import_profile(
        explicit=profile,
        yaml_task=peek.task_hint,
        layout_hint=peek.layout,
    )
    need_layout: ImportLayout = "classify" if resolved == "classify" else "detect"
    pkg = (
        peek
        if peek.layout == need_layout
        else parse_yolo_zip(zip_bytes, force_layout=need_layout)
    )
    if not pkg.images:
        raise ValidationAppError("包内无图像")
    shape_type = PROFILE_SHAPE_TYPE[resolved]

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
        _ensure_profile_annotation_type(ds, resolved)
        # 类别在 Job 内按是否空集决定 replace/merge；此处仅预热空集词表
        if cnt == 0:
            ensure_classes_from_names(db, ds.id, pkg.classes, replace_enabled=True)
    elif dataset_name and dataset_name.strip():
        ds = Dataset(
            project_id=project_id,
            name=dataset_name.strip(),
            enabled_annotation_types=[shape_type],
            created_by=user_id,
        )
        db.add(ds)
        db.flush()
        ensure_classes_from_names(db, ds.id, pkg.classes, replace_enabled=True)
    else:
        raise ValidationAppError("须提供 datasetName 或 datasetId")

    imp = DatasetImport(
        project_id=project_id,
        dataset_id=ds.id,
        package_name=(package_name or "package.zip").strip() or "package.zip",
        status="pending",
        stats={"profile": resolved},
        created_by=user_id,
    )
    db.add(imp)
    db.flush()

    backend = get_default_write_backend()
    key = f"proj/{project_id}/imports/{imp.id}.zip"
    get_blob_store(backend).put(key, zip_bytes, content_type="application/zip")
    imp.storage_backend = backend
    imp.storage_key = key

    job = enqueue_job(
        db,
        "yolo_import",
        {"import_id": str(imp.id), "profile": resolved},
        project_id=project_id,
        created_by=user_id,
    )
    imp.job_id = job.id
    db.commit()
    db.refresh(imp)
    logger.info(
        "dataset_import_created import_id=%s dataset_id=%s job_id=%s profile=%s images=%s",
        imp.id,
        ds.id,
        job.id,
        resolved,
        len(pkg.images),
    )
    return imp
