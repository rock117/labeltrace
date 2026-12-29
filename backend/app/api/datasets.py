"""数据集 API（创建、成员、加入抽帧成员）。"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel, Field
from sqlalchemy import func, select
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
from app.annotation.registry import REGISTERED_TYPES, get_registry
from app.core.errors import (
    ConflictError,
    ForbiddenError,
    NotFoundError,
    ValidationAppError,
)
from app.core.logging import get_logger
from app.db.session import get_db
from app.models.annotation import Annotation
from app.models.asset import Asset
from app.models.assist_suggestion import AssistSuggestion
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.models.dataset_tag import DatasetTag
from app.models.frame_extract_job import FrameExtractJob
from app.models.membership import Membership
from app.models.tag import Tag
from app.services.ann_status import coerce_ann_status
from app.services.annotation_provenance import (
    derive_image_origin,
    items_have_assist,
)
from app.services.assignment import (
    apply_assignee,
    default_owner_assignee_id,
    must_list_mine_only,
    resolve_assignee_user_id,
    usernames_for_ids,
)
from app.services.project_classes import (
    classes_as_dicts,
    enable_all_project_classes,
    list_project_classes,
    set_dataset_class_ids,
)
from app.services.project_tags import project_tags

router = APIRouter(tags=["datasets"])
logger = get_logger("labeltrace.api.datasets")

Split = Literal["train", "val", "test", "unassigned"]


class DatasetClassOut(BaseModel):
    id: UUID
    name: str
    idx: int
    color: str | None = None


class DatasetCreate(BaseModel):
    """只建工作区。类别在项目词表创建，再经 PUT /classes 按 classIds 启用。"""

    name: str = Field(..., min_length=1, max_length=256)
    enabled_annotation_types: list[str] = Field(
        default_factory=lambda: ["rect"],
        alias="enabledAnnotationTypes",
    )
    review_mode: Literal["off", "on"] = Field(
        default="off", alias="reviewMode"
    )

    model_config = {"populate_by_name": True}


class DatasetTagBrief(BaseModel):
    id: UUID
    name: str


class DatasetOut(BaseModel):
    id: UUID
    project_id: UUID
    name: str
    classes: list[DatasetClassOut]
    tags: list[DatasetTagBrief] = Field(default_factory=list)
    enabled_annotation_types: list[str]
    review_mode: str = "off"
    created_at: datetime | None = None
    created_by: str | None = None
    created_by_username: str | None = None
    # 成员张数；ready_count / submitted_count（别名）为 status=ready
    member_count: int = 0
    ready_count: int = 0
    submitted_count: int = 0  # 兼容旧前端：等于 ready_count

    model_config = {"from_attributes": True}


class DatasetClassesIn(BaseModel):
    class_ids: list[UUID] = Field(default_factory=list, alias="classIds")

    model_config = {"populate_by_name": True}


class DatasetClassesPutOut(DatasetOut):
    """PUT /classes：数据集当前态 + 因仍被标注引用而未停用的类别。"""

    skipped_disable_class_ids: list[UUID] = Field(
        default_factory=list, alias="skippedDisableClassIds"
    )
    skipped_disable_names: list[str] = Field(
        default_factory=list, alias="skippedDisableNames"
    )

    model_config = {"from_attributes": True, "populate_by_name": True}


class AddAssetsIn(BaseModel):
    asset_ids: list[UUID] = Field(..., min_length=1)
    split: Split = "unassigned"


class AddFromLibraryIn(BaseModel):
    """按素材库批量加入：服务端查库内 image。

    - 不传 limit：整库全部可见 image
    - 传 limit/offset：与列表接口同一分页窗口（「加入当前页」）
    """

    library_id: UUID = Field(..., alias="libraryId")
    split: Split = "unassigned"
    limit: int | None = Field(None, ge=1, le=200)
    offset: int = Field(0, ge=0)

    model_config = {"populate_by_name": True}


class AddFromLibraryOut(BaseModel):
    library_image_count: int = Field(
        ..., description="该库可见 image 总数（整库口径，非本页条数）"
    )
    scanned: int = Field(..., description="本次实际扫描并尝试加入的条数")
    inserted: int = Field(..., description="新加入或软删恢复的条数")
    existing: int = Field(..., description="本已在集中、未改写的条数")


class PreviewShapeOut(BaseModel):
    """成员缩略图叠加用轻量几何（绝对像素坐标）。"""

    type: str
    class_id: UUID = Field(alias="classId")
    class_name: str | None = Field(default=None, alias="className")
    color: str | None = None
    bbox: list[float] | None = None

    model_config = {"populate_by_name": True}


class ClassCountOut(BaseModel):
    class_id: UUID = Field(alias="classId")
    name: str
    color: str | None = None
    count: int

    model_config = {"populate_by_name": True}


class DatasetAssetOut(BaseModel):
    asset_id: UUID
    split: str
    media_kind: str
    filename: str
    annotation_status: (
        Literal["in_review", "rejected", "ready"] | None
    ) = None
    # 兼容：status=rejected
    annotation_rejected: bool = False
    reject_reason: str | None = None
    assignee_user_id: str | None = None
    assignee_username: str | None = None
    has_assist_suggestion: bool = False
    has_assist_shapes: bool = False
    # 当前工作区 assist 几何上的模型显示名（去重后取第一条）
    assist_model_name: str | None = None
    preview_shapes: list[PreviewShapeOut] = Field(default_factory=list)


class DatasetMemberStatusCounts(BaseModel):
    all: int = 0
    none: int = 0
    draft: int = 0  # 已废弃，恒 0（兼容旧客户端）
    in_review: int = 0
    rejected: int = 0
    ready: int = 0
    submitted: int = 0  # 兼容：等于 ready
    ready_empty: int = 0
    has_assist_suggestion: int = 0
    has_assist_shapes: int = 0
    # 未处理（无工作标注）
    todo_annotate: int = 0


class DatasetAssetsPage(BaseModel):
    items: list[DatasetAssetOut]
    total: int
    limit: int
    offset: int
    status_counts: DatasetMemberStatusCounts
    class_counts: list[ClassCountOut] = Field(default_factory=list)


class AddExtractFramesIn(BaseModel):
    extract_job_id: UUID
    split: Split = "unassigned"


class MemberPatch(BaseModel):
    """split 与 assignee 均可选；显式传 assigneeUserId: null 表示清空分配。"""

    split: Split | None = None
    assignee_user_id: str | None = Field(
        default=None, alias="assigneeUserId"
    )

    model_config = {"populate_by_name": True}


class AssignmentsIn(BaseModel):
    asset_ids: list[UUID] = Field(..., min_length=1, alias="assetIds")
    assignee_user_id: str | None = Field(
        default=None, alias="assigneeUserId"
    )

    model_config = {"populate_by_name": True}


_PREVIEW_SHAPE_CAP = 30


def _bbox_from_item(item: dict) -> list[float] | None:
    """从 shape 抽出预览用轴对齐 bbox；无几何则 None。"""
    t = item.get("type")
    if t == "rect":
        raw = item.get("bbox")
        if not isinstance(raw, (list, tuple)) or len(raw) < 4:
            return None
        try:
            return [float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3])]
        except (TypeError, ValueError):
            return None
    if t == "obb":
        try:
            cx, cy = float(item["cx"]), float(item["cy"])
            w, h = float(item["w"]), float(item["h"])
        except (KeyError, TypeError, ValueError):
            return None
        return [cx - w / 2, cy - h / 2, cx + w / 2, cy + h / 2]
    if t == "polygon":
        pts = item.get("points")
        if not isinstance(pts, list) or len(pts) < 2:
            return None
        xs: list[float] = []
        ys: list[float] = []
        for p in pts:
            if not isinstance(p, (list, tuple)) or len(p) < 2:
                continue
            try:
                xs.append(float(p[0]))
                ys.append(float(p[1]))
            except (TypeError, ValueError):
                continue
        if not xs:
            return None
        return [min(xs), min(ys), max(xs), max(ys)]
    if t == "keypoint":
        pts = item.get("points")
        if not isinstance(pts, list) or not pts:
            return None
        xs = []
        ys = []
        for p in pts:
            if not isinstance(p, dict):
                continue
            try:
                xs.append(float(p["x"]))
                ys.append(float(p["y"]))
            except (KeyError, TypeError, ValueError):
                continue
        if not xs:
            return None
        pad = 4.0
        return [min(xs) - pad, min(ys) - pad, max(xs) + pad, max(ys) + pad]
    if t == "mask":
        strokes = item.get("strokes")
        if not isinstance(strokes, list):
            return None
        xs = []
        ys = []
        for stroke in strokes:
            if not isinstance(stroke, dict):
                continue
            for p in stroke.get("points") or []:
                if not isinstance(p, (list, tuple)) or len(p) < 2:
                    continue
                try:
                    xs.append(float(p[0]))
                    ys.append(float(p[1]))
                except (TypeError, ValueError):
                    continue
        if not xs:
            return None
        return [min(xs), min(ys), max(xs), max(ys)]
    return None


def _preview_shapes_from_items(
    items: list,
    *,
    class_meta: dict[str, tuple[str, str | None]],
    cap: int = _PREVIEW_SHAPE_CAP,
) -> list[PreviewShapeOut]:
    out: list[PreviewShapeOut] = []
    for raw in items:
        if len(out) >= cap:
            break
        if not isinstance(raw, dict):
            continue
        cid = raw.get("classId")
        if not cid:
            continue
        sid = str(cid)
        try:
            uid = UUID(sid)
        except (TypeError, ValueError):
            continue
        name, color = class_meta.get(sid, (None, None))
        stype = str(raw.get("type") or "rect")
        bbox = _bbox_from_item(raw)
        out.append(
            PreviewShapeOut(
                type=stype,
                class_id=uid,
                class_name=name,
                color=color,
                bbox=bbox,
            )
        )
    return out


def _count_class_instances(
    items_by_asset: dict[UUID, list],
    asset_ids: list[UUID],
    *,
    class_meta: dict[str, tuple[str, str | None]],
) -> list[ClassCountOut]:
    tallies: dict[str, int] = {}
    for aid in asset_ids:
        for raw in items_by_asset.get(aid) or []:
            if not isinstance(raw, dict):
                continue
            cid = raw.get("classId")
            if not cid:
                continue
            sid = str(cid)
            tallies[sid] = tallies.get(sid, 0) + 1
    ranked = sorted(tallies.items(), key=lambda kv: (-kv[1], kv[0]))
    out: list[ClassCountOut] = []
    for sid, n in ranked:
        if n <= 0:
            continue
        name, color = class_meta.get(sid, (sid, None))
        try:
            uid = UUID(sid)
        except (TypeError, ValueError):
            continue
        out.append(
            ClassCountOut(class_id=uid, name=name or sid, color=color, count=n)
        )
    return out


def _asset_out(
    asset_id: UUID,
    split: str,
    media_kind: str,
    filename: str,
    *,
    annotation_status: (
        Literal["in_review", "rejected", "ready"] | None
    ) = None,
    annotation_rejected: bool = False,
    reject_reason: str | None = None,
    assignee_user_id: str | None = None,
    assignee_username: str | None = None,
    has_assist_suggestion: bool = False,
    has_assist_shapes: bool = False,
    assist_model_name: str | None = None,
    preview_shapes: list[PreviewShapeOut] | None = None,
) -> DatasetAssetOut:
    return DatasetAssetOut(
        asset_id=asset_id,
        split=split,
        media_kind=media_kind,
        filename=filename,
        annotation_status=annotation_status,
        annotation_rejected=annotation_rejected,
        reject_reason=reject_reason,
        assignee_user_id=assignee_user_id,
        assignee_username=assignee_username,
        has_assist_suggestion=has_assist_suggestion,
        has_assist_shapes=has_assist_shapes,
        assist_model_name=assist_model_name,
        preview_shapes=list(preview_shapes or []),
    )


def _member_progress(
    db: Session, dataset_ids: list[UUID]
) -> dict[UUID, tuple[int, int]]:
    """返回 dataset_id → (member_count, ready_count)。"""
    if not dataset_ids:
        return {}
    member_rows = db.execute(
        select(DatasetAsset.dataset_id, func.count())
        .where(DatasetAsset.dataset_id.in_(dataset_ids))
        .group_by(DatasetAsset.dataset_id)
    ).all()
    members = {did: int(n) for did, n in member_rows}
    ready_rows = db.execute(
        select(DatasetAsset.dataset_id, func.count())
        .join(
            Annotation,
            (Annotation.dataset_id == DatasetAsset.dataset_id)
            & (Annotation.asset_id == DatasetAsset.asset_id),
        )
        .where(
            DatasetAsset.dataset_id.in_(dataset_ids),
            Annotation.status.in_(("ready", "submitted")),
        )
        .group_by(DatasetAsset.dataset_id)
    ).all()
    ready = {did: int(n) for did, n in ready_rows}
    return {
        did: (members.get(did, 0), ready.get(did, 0)) for did in dataset_ids
    }


def _tags_by_dataset(
    db: Session, datasets: list[Dataset]
) -> dict[UUID, list[DatasetTagBrief]]:
    result: dict[UUID, list[DatasetTagBrief]] = {}
    if not datasets:
        return result
    rows = db.execute(
        select(DatasetTag.dataset_id, Tag.id, Tag.name)
        .join(Tag, Tag.id == DatasetTag.tag_id)
        .join(Dataset, Dataset.id == DatasetTag.dataset_id)
        .where(
            DatasetTag.dataset_id.in_([ds.id for ds in datasets]),
            Tag.project_id == Dataset.project_id,
        )
        .order_by(Tag.name)
    )
    for did, tid, name in rows:
        result.setdefault(did, []).append(DatasetTagBrief(id=tid, name=name))
    return result


def _dataset_out(
    db: Session,
    ds: Dataset,
    *,
    created_by_username: str | None = None,
    member_count: int | None = None,
    submitted_count: int | None = None,
    tags: list[DatasetTagBrief] | None = None,
) -> DatasetOut:
    rows = classes_as_dicts(db, ds.id)
    username = created_by_username
    if username is None and ds.created_by:
        username = usernames_for_ids(db, [ds.created_by]).get(ds.created_by)
    if member_count is None or submitted_count is None:
        prog = _member_progress(db, [ds.id]).get(ds.id, (0, 0))
        if member_count is None:
            member_count = prog[0]
        if submitted_count is None:
            submitted_count = prog[1]
    return DatasetOut(
        id=ds.id,
        project_id=ds.project_id,
        name=ds.name,
        tags=tags if tags is not None else _tags_by_dataset(db, [ds]).get(ds.id, []),
        classes=[
            DatasetClassOut(
                id=UUID(r["id"]),
                name=r["name"],
                idx=r["idx"],
                color=r.get("color"),
            )
            for r in rows
        ],
        enabled_annotation_types=list(ds.enabled_annotation_types or ["rect"]),
        review_mode=getattr(ds, "review_mode", None) or "off",
        created_at=ds.created_at,
        created_by=ds.created_by,
        created_by_username=username,
        member_count=member_count,
        ready_count=submitted_count,
        submitted_count=submitted_count,
    )


def _datasets_out(db: Session, datasets: list[Dataset]) -> list[DatasetOut]:
    names = usernames_for_ids(
        db, [ds.created_by for ds in datasets if ds.created_by]
    )
    progress = _member_progress(db, [ds.id for ds in datasets])
    tags = _tags_by_dataset(db, datasets)
    return [
        _dataset_out(
            db,
            ds,
            created_by_username=(
                names.get(ds.created_by) if ds.created_by else None
            ),
            member_count=progress.get(ds.id, (0, 0))[0],
            submitted_count=progress.get(ds.id, (0, 0))[1],
            tags=tags.get(ds.id, []),
        )
        for ds in datasets
    ]


@router.post(
    "/projects/{project_id}/datasets",
    response_model=DatasetOut,
    status_code=201,
)
def create_dataset(
    project_id: UUID,
    body: DatasetCreate,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    _: Annotated[Membership, Depends(require_project_role(*WRITE_ROLES))],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetOut:
    types = body.enabled_annotation_types or ["rect"]
    ds = Dataset(
        project_id=project_id,
        name=body.name.strip(),
        enabled_annotation_types=types,
        review_mode=body.review_mode or "off",
        created_by=user.id,
    )
    db.add(ds)
    db.flush()
    enable_all_project_classes(db, ds.id, project_id)
    db.commit()
    db.refresh(ds)
    logger.info("dataset_created dataset_id=%s", ds.id)
    from app.services.system_events import record_audit

    record_audit(
        action="dataset.create",
        summary=f"创建数据集「{ds.name}」",
        project_id=project_id,
        actor_user_id=user.id,
        resource_type="dataset",
        resource_id=ds.id,
        detail={"name": ds.name},
    )
    return _dataset_out(db, ds)


@router.get(
    "/projects/{project_id}/datasets",
    response_model=list[DatasetOut],
)
def list_datasets(
    project_id: UUID,
    _: Annotated[Membership, Depends(require_project_role(*ALL_ROLES))],
    db: Annotated[Session, Depends(get_db)],
    tag_ids: Annotated[list[UUID] | None, Query(description="项目标签并集")] = None,
) -> list[DatasetOut]:
    stmt = select(Dataset).where(Dataset.project_id == project_id)
    if tag_ids:
        project_tags(db, project_id, tag_ids)
        stmt = stmt.where(
            Dataset.id.in_(
                select(DatasetTag.dataset_id).where(DatasetTag.tag_id.in_(tag_ids))
            )
        )
    # 维持已有项目数据集目录契约；在服务端筛选，成员列表仍单独分页。
    rows = list(db.scalars(stmt.order_by(Dataset.created_at.desc())))
    return _datasets_out(db, rows)


@router.get("/datasets/{dataset_id}", response_model=DatasetOut)
def get_dataset(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetOut:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return _dataset_out(db, ds)


class DatasetIngestRootsOut(BaseModel):
    """数据集相关的服务器源目录：加载任务根 + 成员硬链接源根。"""

    roots: list[str]


@router.get(
    "/datasets/{dataset_id}/ingest-roots",
    response_model=DatasetIngestRootsOut,
)
def list_dataset_ingest_roots(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetIngestRootsOut:
    """只采用明确绑定本数据集的服务器加载任务根目录。

    不根据成员素材的 source_abspath 反推：成员可能来自素材库共享/加入数据集，
    其路径属于素材库导入，不是「本数据集从服务器导入」。
    """
    from app.models.ingest_run import IngestRun

    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")

    roots: set[str] = set()
    for run in db.scalars(
        select(IngestRun).where(
            IngestRun.dataset_id == dataset_id,
            IngestRun.status == "succeeded",
        )
    ).all():
        if run.media_root:
            roots.add(run.media_root)
        if run.yolo_root:
            roots.add(run.yolo_root)
    return DatasetIngestRootsOut(roots=sorted(roots))


class DatasetPatch(BaseModel):
    name: str | None = None
    enabled_annotation_types: list[str] | None = Field(
        default=None, alias="enabledAnnotationTypes"
    )
    review_mode: Literal["off", "on"] | None = Field(
        default=None, alias="reviewMode"
    )

    model_config = {"populate_by_name": True}


class EnabledAnnotationTypesIn(BaseModel):
    enabled_annotation_types: list[str] = Field(
        ..., alias="enabledAnnotationTypes"
    )

    model_config = {"populate_by_name": True}


def _set_enabled_annotation_types(
    db: Session, ds: Dataset, types: list[str]
) -> None:
    cleaned: list[str] = []
    seen: set[str] = set()
    for raw in types:
        t = str(raw).strip()
        if not t or t in seen:
            continue
        if t not in REGISTERED_TYPES or not get_registry().is_registered(t):
            raise ValidationAppError(f"未知或不支持的标注类型: {t}")
        seen.add(t)
        cleaned.append(t)
    if not cleaned:
        raise ValidationAppError("至少启用一种标注类型")
    prev = set(ds.enabled_annotation_types or [])
    removed = prev - set(cleaned)
    if removed:
        for ann in db.scalars(
            select(Annotation).where(Annotation.dataset_id == ds.id)
        ).all():
            items = (ann.shapes or {}).get("items") or []
            for item in items:
                if isinstance(item, dict) and item.get("type") in removed:
                    raise ConflictError(
                        f"标注类型 {item.get('type')} 仍被本数据集标注引用，无法停用"
                    )
    ds.enabled_annotation_types = cleaned


@router.patch("/datasets/{dataset_id}", response_model=DatasetOut)
def patch_dataset(
    dataset_id: UUID,
    body: DatasetPatch,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetOut:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    if body.name is not None:
        name = body.name.strip()
        if not name:
            raise ValidationAppError("数据集名称无效")
        if len(name) > 256:
            raise ValidationAppError("数据集名称过长")
        ds.name = name
    if body.enabled_annotation_types is not None:
        _set_enabled_annotation_types(db, ds, body.enabled_annotation_types)
    if body.review_mode is not None:
        from app.services.ann_status import STATUS_IN_REVIEW, STATUS_READY

        prev = getattr(ds, "review_mode", None) or "off"
        ds.review_mode = body.review_mode
        # 关闭审核时：将待审提升为就绪，避免卡在不可发版态
        if prev == "on" and body.review_mode == "off":
            for ann in db.scalars(
                select(Annotation).where(
                    Annotation.dataset_id == ds.id,
                    Annotation.status == STATUS_IN_REVIEW,
                )
            ).all():
                ann.status = STATUS_READY
                ann.updated_by = user.id
    if (
        body.name is None
        and body.enabled_annotation_types is None
        and body.review_mode is None
    ):
        raise ValidationAppError(
            "请至少提供 name、enabledAnnotationTypes 或 reviewMode"
        )
    db.commit()
    db.refresh(ds)
    logger.info("dataset_patched dataset_id=%s", dataset_id)
    from app.services.system_events import record_audit

    record_audit(
        action="dataset.update",
        summary=f"更新数据集「{ds.name}」",
        project_id=ds.project_id,
        actor_user_id=user.id,
        resource_type="dataset",
        resource_id=ds.id,
        detail={
            "name": body.name,
            "review_mode": body.review_mode,
            "enabled_annotation_types": body.enabled_annotation_types,
        },
    )
    return _dataset_out(db, ds)


@router.put(
    "/datasets/{dataset_id}/annotation-types",
    response_model=DatasetOut,
)
def put_annotation_types(
    dataset_id: UUID,
    body: EnabledAnnotationTypesIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetOut:
    """单独更新启用标注类型，避免与重命名 PATCH 混淆。"""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    _set_enabled_annotation_types(db, ds, body.enabled_annotation_types)
    db.commit()
    db.refresh(ds)
    return _dataset_out(db, ds)


@router.put("/datasets/{dataset_id}/classes", response_model=DatasetClassesPutOut)
def put_dataset_classes(
    dataset_id: UUID,
    body: DatasetClassesIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetClassesPutOut:
    """按顺序启用项目词表中的类别。

    请求停用但仍被本集标注引用的类别保留启用，并在
    skippedDisableClassIds / skippedDisableNames 中列出；其余按请求应用。
    """
    _, skipped = set_dataset_class_ids(
        db,
        dataset_id=dataset_id,
        class_ids=list(body.class_ids),
        user_id=user.id,
    )
    ds = db.get(Dataset, dataset_id)
    assert ds is not None
    base = _dataset_out(db, ds)
    return DatasetClassesPutOut(
        **base.model_dump(),
        skipped_disable_class_ids=[c.id for c in skipped],
        skipped_disable_names=[c.name for c in skipped],
    )


def _upsert_one_dataset_asset(
    db: Session,
    *,
    dataset_id: UUID,
    project_id: UUID,
    asset: Asset,
    split: Split,
    default_assignee: str | None,
    name_map: dict[str, str],
    actor_user_id: str | None = None,
) -> tuple[DatasetAssetOut, Literal["inserted", "existing"]]:
    """单条加入或恢复；已在集中则原样返回。"""
    from app.db.soft_delete import INCLUDE_DELETED, restore_deleted

    if asset.project_id != project_id:
        raise ValidationAppError(f"跨项目或无效素材: {asset.id}")
    if asset.media_kind == "video":
        raise ValidationAppError("不能将 video 直接加入数据集，请使用 frame/image")
    existing = db.get(
        DatasetAsset,
        (dataset_id, asset.id),
        execution_options=INCLUDE_DELETED,
    )
    if existing is not None and existing.is_deleted == 1:
        restore_deleted(existing)
        existing.split = split
        apply_assignee(
            existing,
            assignee_user_id=default_assignee,
            actor_user_id=actor_user_id,
        )
        assignee_uid = default_assignee
        out_split = split
        kind: Literal["inserted", "existing"] = "inserted"
    elif existing is None:
        row = DatasetAsset(
            dataset_id=dataset_id,
            asset_id=asset.id,
            split=split,
        )
        apply_assignee(
            row,
            assignee_user_id=default_assignee,
            actor_user_id=actor_user_id,
        )
        db.add(row)
        assignee_uid = default_assignee
        out_split = split
        kind = "inserted"
    else:
        assignee_uid = existing.assignee_user_id
        out_split = existing.split
        kind = "existing"
    return (
        _asset_out(
            asset.id,
            out_split,
            asset.media_kind,
            asset.filename,
            assignee_user_id=assignee_uid,
            assignee_username=name_map.get(assignee_uid)
            if assignee_uid
            else None,
        ),
        kind,
    )


@router.post("/datasets/{dataset_id}/assets", response_model=list[DatasetAssetOut])
def add_assets(
    dataset_id: UUID,
    body: AddAssetsIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DatasetAssetOut]:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")

    default_assignee = default_owner_assignee_id(db, ds.project_id, user.id)
    name_map = usernames_for_ids(
        db, [default_assignee] if default_assignee else []
    )
    out: list[DatasetAssetOut] = []
    for aid in body.asset_ids:
        asset = db.get(Asset, aid)
        if asset is None:
            raise ValidationAppError(f"跨项目或无效素材: {aid}")
        row, _ = _upsert_one_dataset_asset(
            db,
            dataset_id=dataset_id,
            project_id=ds.project_id,
            asset=asset,
            split=body.split,
            default_assignee=default_assignee,
            name_map=name_map,
            actor_user_id=user.id,
        )
        out.append(row)
    db.commit()
    logger.info(
        "dataset_assets_added dataset_id=%s count=%s", dataset_id, len(body.asset_ids)
    )
    return out


@router.post(
    "/datasets/{dataset_id}/assets/from-library",
    response_model=AddFromLibraryOut,
)
def add_assets_from_library(
    dataset_id: UUID,
    body: AddFromLibraryIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> AddFromLibraryOut:
    """将某素材库可见 image 加入数据集（整库或 limit/offset 一页；前端不必交 id 列表）。"""
    from app.models.library import Library
    from app.models.library_asset import LibraryAsset

    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    library = db.get(Library, body.library_id)
    if library is None:
        raise NotFoundError("素材库不存在")
    if library.project_id != ds.project_id:
        raise ValidationAppError("素材库与数据集不在同一项目")

    base = (
        LibraryAsset.library_id == body.library_id,
        Asset.library_visible.is_(True),
        Asset.media_kind == "image",
    )
    library_image_count = (
        db.scalar(
            select(func.count())
            .select_from(Asset)
            .join(LibraryAsset, LibraryAsset.asset_id == Asset.id)
            .where(*base)
        )
        or 0
    )
    q = (
        select(Asset)
        .join(LibraryAsset, LibraryAsset.asset_id == Asset.id)
        .where(*base)
        .order_by(Asset.created_at.desc())
    )
    if body.limit is not None:
        q = q.offset(body.offset).limit(body.limit)
    assets = list(db.scalars(q).all())

    default_assignee = default_owner_assignee_id(db, ds.project_id, user.id)
    name_map = usernames_for_ids(
        db, [default_assignee] if default_assignee else []
    )
    inserted = 0
    existing = 0
    for asset in assets:
        _, kind = _upsert_one_dataset_asset(
            db,
            dataset_id=dataset_id,
            project_id=ds.project_id,
            asset=asset,
            split=body.split,
            default_assignee=default_assignee,
            name_map=name_map,
            actor_user_id=user.id,
        )
        if kind == "inserted":
            inserted += 1
        else:
            existing += 1
    db.commit()
    logger.info(
        "dataset_assets_from_library dataset_id=%s library_id=%s "
        "library_total=%s scanned=%s limit=%s offset=%s inserted=%s existing=%s",
        dataset_id,
        body.library_id,
        library_image_count,
        len(assets),
        body.limit,
        body.offset,
        inserted,
        existing,
    )
    return AddFromLibraryOut(
        library_image_count=library_image_count,
        scanned=len(assets),
        inserted=inserted,
        existing=existing,
    )


@router.delete("/datasets/{dataset_id}/assets/{asset_id}", status_code=204)
def remove_asset(
    dataset_id: UUID,
    asset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> None:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    from app.db.soft_delete import mark_deleted

    row = db.get(DatasetAsset, (dataset_id, asset_id))
    if row is None:
        raise NotFoundError("成员不存在")
    mark_deleted(row, user.id)
    db.commit()


@router.patch(
    "/datasets/{dataset_id}/assets/{asset_id}",
    response_model=DatasetAssetOut,
)
def patch_member(
    dataset_id: UUID,
    asset_id: UUID,
    body: MemberPatch,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> DatasetAssetOut:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    row = db.get(DatasetAsset, (dataset_id, asset_id))
    if row is None:
        raise NotFoundError("成员不存在")
    asset = db.get(Asset, asset_id)
    if asset is None:
        raise NotFoundError("素材不存在")
    if body.split is not None:
        row.split = body.split
    if "assignee_user_id" in body.model_fields_set:
        if not has_any_role(m, OWNER_ROLES):
            raise ForbiddenError("仅负责人可改任务分配")
        apply_assignee(
            row,
            assignee_user_id=resolve_assignee_user_id(
                db, ds.project_id, body.assignee_user_id
            ),
            actor_user_id=user.id,
        )
    db.commit()
    names = usernames_for_ids(
        db, [row.assignee_user_id] if row.assignee_user_id else []
    )
    return _asset_out(
        asset_id,
        row.split,
        asset.media_kind,
        asset.filename,
        assignee_user_id=row.assignee_user_id,
        assignee_username=names.get(row.assignee_user_id)
        if row.assignee_user_id
        else None,
    )


@router.post(
    "/datasets/{dataset_id}/assignments",
    response_model=list[DatasetAssetOut],
)
def assign_members(
    dataset_id: UUID,
    body: AssignmentsIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DatasetAssetOut]:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, OWNER_ROLES):
        raise ForbiddenError("仅负责人可分配任务")
    target = resolve_assignee_user_id(db, ds.project_id, body.assignee_user_id)
    names = usernames_for_ids(db, [target] if target else [])
    out: list[DatasetAssetOut] = []
    for aid in body.asset_ids:
        row = db.get(DatasetAsset, (dataset_id, aid))
        if row is None:
            raise NotFoundError(f"成员不存在: {aid}")
        asset = db.get(Asset, aid)
        if asset is None:
            raise NotFoundError(f"素材不存在: {aid}")
        apply_assignee(
            row,
            assignee_user_id=target,
            actor_user_id=user.id,
        )
        out.append(
            _asset_out(
                aid,
                row.split,
                asset.media_kind,
                asset.filename,
                assignee_user_id=target,
                assignee_username=names.get(target) if target else None,
            )
        )
    db.commit()
    logger.info(
        "dataset_assignments dataset_id=%s count=%s assignee=%s",
        dataset_id,
        len(body.asset_ids),
        target,
    )
    return out


def _ann_status_of(
    raw: tuple[str, bool, bool] | None,
) -> Literal["in_review", "rejected", "ready"] | None:
    """raw: (status, has_shapes, has_rejected_at)。无记录 → None。"""
    if raw is None:
        return None
    st, _has_shapes, has_rej = raw
    from app.services.ann_status import coerce_ann_status
    from datetime import datetime, timezone

    # coerce 只需 rejected_at 是否非空
    fake_at = datetime.now(timezone.utc) if has_rej else None
    return coerce_ann_status(st, rejected_at=fake_at)


def _member_status_key(
    ann_status: Literal["in_review", "rejected", "ready"] | None,
) -> Literal["none", "in_review", "rejected", "ready"]:
    if ann_status == "ready":
        return "ready"
    if ann_status == "in_review":
        return "in_review"
    if ann_status == "rejected":
        return "rejected"
    return "none"


@router.get("/datasets/{dataset_id}/assets", response_model=DatasetAssetsPage)
def list_members(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    mine: Annotated[bool, Query()] = False,
    ann_status: Annotated[
        Literal[
            "all",
            "none",
            "in_review",
            "rejected",
            "ready",
            "submitted",
            "ready_empty",
            "todo_annotate",
            "draft",  # 已废弃：等同 none（无匹配）
        ],
        Query(),
    ] = "all",
    assist: Annotated[
        Literal["all", "suggestion", "shapes"] | None,
        Query(),
    ] = "all",
    assignee: Annotated[str | None, Query()] = None,
    source_kind: Annotated[
        Literal["upload", "ingest", "import", "extract"] | None, Query()
    ] = None,
    extract_job_id: Annotated[UUID | None, Query()] = None,
    import_id: Annotated[UUID | None, Query()] = None,
    class_id: Annotated[UUID | None, Query()] = None,
    frame_index_min: Annotated[int | None, Query(ge=0)] = None,
    frame_index_max: Annotated[int | None, Query(ge=0)] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
    focus_asset_id: Annotated[UUID | None, Query()] = None,
) -> DatasetAssetsPage:
    """数据集成员分页列表（D14）。纯 annotator 默认只见自己的。

    assignee: 省略=全部；`unassigned`=未分配；否则为 users.id。
    source_kind / extract_job_id / import_id：按素材来源筛选（显式字段，不猜测）。
    frame_index_min / frame_index_max：按 Asset.frame_index 闭区间筛选（宜配合
    extract_job_id；无 frame_index 的成员不命中）。
    assist: suggestion=当前有未处理建议；shapes=当前工作区含自动标注几何。
    ann_status=ready_empty：就绪且 shapes.items 为空（无目标）。
    ann_status=todo_annotate：仅未处理（无工作标注）；rejected：status=rejected。
    class_id：仅保留工作区标注 shapes 中至少含该 classId 的成员；与其它筛选 AND 联合。
    若传 focus_asset_id，则忽略传入的 offset，改为返回包含该素材的那一页。
    """
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    force_mine = must_list_mine_only(m)
    filter_mine = force_mine or mine
    q = select(DatasetAsset).where(DatasetAsset.dataset_id == dataset_id)
    if filter_mine:
        q = q.where(DatasetAsset.assignee_user_id == user.id)
    elif assignee == "unassigned":
        q = q.where(DatasetAsset.assignee_user_id.is_(None))
    elif assignee:
        q = q.where(DatasetAsset.assignee_user_id == assignee)

    need_frame_range = frame_index_min is not None or frame_index_max is not None
    need_asset_join = bool(
        source_kind or extract_job_id or import_id or need_frame_range
    )
    if need_asset_join:
        q = q.join(Asset, Asset.id == DatasetAsset.asset_id)
        if extract_job_id is not None:
            q = q.where(Asset.extract_job_id == extract_job_id)
        elif source_kind == "extract":
            q = q.where(
                Asset.media_kind == "frame",
                Asset.extract_job_id.is_not(None),
            )
        elif source_kind == "upload":
            q = q.where(Asset.origin == "upload", Asset.media_kind == "image")
        elif source_kind == "ingest":
            q = q.where(Asset.origin == "ingest", Asset.media_kind == "image")
        elif source_kind == "import":
            q = q.where(Asset.origin == "import")
            if import_id is not None:
                q = q.where(Asset.import_id == import_id)
        elif import_id is not None:
            q = q.where(Asset.origin == "import", Asset.import_id == import_id)
        if need_frame_range:
            q = q.where(Asset.frame_index.is_not(None))
            if frame_index_min is not None:
                q = q.where(Asset.frame_index >= frame_index_min)
            if frame_index_max is not None:
                q = q.where(Asset.frame_index <= frame_index_max)

    rows = list(db.scalars(q).all())
    asset_ids = [r.asset_id for r in rows]
    # status, has_shapes, has_rejected_at, reject_reason
    status_map: dict[UUID, tuple[str, bool, bool, str | None]] = {}
    items_by_asset: dict[UUID, list] = {}
    suggest_ids: set[UUID] = set()
    if asset_ids:
        for ann in db.scalars(
            select(Annotation).where(
                Annotation.dataset_id == dataset_id,
                Annotation.asset_id.in_(asset_ids),
            )
        ).all():
            items = (ann.shapes or {}).get("items") or []
            if not isinstance(items, list):
                items = []
            items_by_asset[ann.asset_id] = items
            coerced = coerce_ann_status(
                ann.status, rejected_at=ann.rejected_at
            )
            rejected = coerced == "rejected"
            status_map[ann.asset_id] = (
                ann.status or "",
                bool(items),
                rejected,
                getattr(ann, "reject_reason", None),
            )
        for sug in db.scalars(
            select(AssistSuggestion).where(
                AssistSuggestion.dataset_id == dataset_id,
                AssistSuggestion.asset_id.in_(asset_ids),
            )
        ).all():
            if sug.items:
                suggest_ids.add(sug.asset_id)

    class_meta = {
        str(c.id): (c.name, c.color)
        for c in list_project_classes(db, ds.project_id)
    }
    # 类别计数：可见成员（mine/分配/来源）上的实例数，不受 ann_status 影响
    class_counts = _count_class_instances(
        items_by_asset, asset_ids, class_meta=class_meta
    )

    # 旧客户端 submitted ≡ ready
    want = "ready" if ann_status == "submitted" else ann_status
    assist_want = assist or "all"
    @dataclass(frozen=True, slots=True)
    class _BuiltRow:
        row: DatasetAsset
        status: Literal["in_review", "rejected", "ready"] | None
        has_sug: bool
        has_assist: bool
        model_name: str | None
        rejected_flag: bool
        reason: str | None

    built: list[_BuiltRow] = []
    counts = DatasetMemberStatusCounts()
    for r in rows:
        raw = status_map.get(r.asset_id)
        has_shapes = bool(raw[1]) if raw is not None else False
        st = _ann_status_of(
            (raw[0], raw[1], raw[2]) if raw is not None else None
        )
        key = _member_status_key(st)
        has_sug = r.asset_id in suggest_ids
        items = items_by_asset.get(r.asset_id) or []
        has_assist = items_have_assist({"items": items})
        _origin, model_names = derive_image_origin(
            has_annotation=raw is not None,
            shapes={"items": items},
        )
        model_name = model_names[0] if model_names else None
        rejected_flag = key == "rejected"
        reason = raw[3] if raw is not None else None
        counts.all += 1
        if key == "none":
            counts.none += 1
            counts.todo_annotate += 1
        elif key == "rejected":
            counts.rejected += 1
        elif key == "in_review":
            counts.in_review += 1
        else:
            counts.ready += 1
            counts.submitted += 1
            if not has_shapes:
                counts.ready_empty += 1
        if has_sug:
            counts.has_assist_suggestion += 1
        if has_assist:
            counts.has_assist_shapes += 1

        if want == "ready_empty":
            if key != "ready" or has_shapes:
                continue
        elif want == "todo_annotate":
            if key != "none":
                continue
        elif want == "draft":
            # 已废弃
            continue
        elif want == "rejected":
            if not rejected_flag:
                continue
        elif want != "all" and key != want:
            continue
        if assist_want == "suggestion" and not has_sug:
            continue
        if assist_want == "shapes" and not has_assist:
            continue
        if class_id is not None:
            want_cid = str(class_id)
            items = items_by_asset.get(r.asset_id) or []
            if not any(
                isinstance(it, dict) and str(it.get("classId") or "") == want_cid
                for it in items
            ):
                continue
        built.append(
            _BuiltRow(
                row=r,
                status=st,
                has_sug=has_sug,
                has_assist=has_assist,
                model_name=model_name,
                rejected_flag=rejected_flag,
                reason=reason,
            )
        )

    total = len(built)
    page_offset = offset
    if focus_asset_id is not None:
        focus_idx = next(
            (
                i
                for i, item in enumerate(built)
                if item.row.asset_id == focus_asset_id
            ),
            None,
        )
        if focus_idx is not None:
            page_offset = (focus_idx // limit) * limit
    page_rows = built[page_offset : page_offset + limit]
    name_map = usernames_for_ids(
        db,
        [
            item.row.assignee_user_id
            for item in page_rows
            if item.row.assignee_user_id
        ],
    )
    out: list[DatasetAssetOut] = []
    for item in page_rows:
        asset = db.get(Asset, item.row.asset_id)
        if asset is None:
            continue
        preview = _preview_shapes_from_items(
            items_by_asset.get(item.row.asset_id) or [],
            class_meta=class_meta,
        )
        out.append(
            _asset_out(
                item.row.asset_id,
                item.row.split,
                asset.media_kind,
                asset.filename,
                annotation_status=item.status,
                annotation_rejected=item.rejected_flag,
                reject_reason=item.reason if item.rejected_flag else None,
                assignee_user_id=item.row.assignee_user_id,
                assignee_username=name_map.get(item.row.assignee_user_id)
                if item.row.assignee_user_id
                else None,
                has_assist_suggestion=item.has_sug,
                has_assist_shapes=item.has_assist,
                assist_model_name=item.model_name if item.has_assist else None,
                preview_shapes=preview,
            )
        )
    return DatasetAssetsPage(
        items=out,
        total=total,
        limit=limit,
        offset=page_offset,
        status_counts=counts,
        class_counts=class_counts,
    )


@router.post(
    "/datasets/{dataset_id}/assets/from-extract",
    response_model=list[DatasetAssetOut],
)
def add_remaining_extract_frames(
    dataset_id: UUID,
    body: AddExtractFramesIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[DatasetAssetOut]:
    """将某次抽帧审查后剩余 frame 全部加入数据集。"""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None or not has_any_role(m, WRITE_ROLES):
        raise ForbiddenError("权限不足")
    extract = db.get(FrameExtractJob, body.extract_job_id)
    if extract is None or extract.project_id != ds.project_id:
        raise NotFoundError("抽帧任务不存在")
    frames = list(
        db.scalars(
            select(Asset).where(
                Asset.extract_job_id == body.extract_job_id,
                Asset.media_kind == "frame",
            )
        ).all()
    )
    if not frames:
        return []
    return add_assets(
        dataset_id=dataset_id,
        body=AddAssetsIn(asset_ids=[f.id for f in frames], split=body.split),
        user=user,
        db=db,
    )
