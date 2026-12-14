"""发版与版本查询；memberSources 工作区摘要；YOLO 导出。"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Any, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from fastapi.responses import Response
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from app.auth.deps import CurrentUser, get_current_user, get_membership
from app.core.errors import ForbiddenError, NotFoundError
from app.core.logging import get_logger
from app.db.session import get_db
from app.jobs.service import JobService, get_job_service
from app.models.dataset import Dataset
from app.models.job import Job
from app.models.project import Project
from app.models.version import DatasetVersion
from app.services.assets import content_disposition_attachment
from app.services.assignment import usernames_for_ids
from app.services.export_yolo import export_storage_key, normalize_export_profile
from app.services.member_sources import build_member_sources
from app.services.versions import apply_version_to_workspace, publish_version
from app.storage.factory import get_blob_store, get_default_write_backend

router = APIRouter(tags=["versions"])
logger = get_logger("labeltrace.api.versions")


class PublishIn(BaseModel):
    name: str = Field(..., min_length=1, max_length=256)
    note: str | None = None
    parent_id: UUID | None = None
    split_train: float = Field(0.7, ge=0, le=1, alias="splitTrain")
    split_val: float = Field(0.2, ge=0, le=1, alias="splitVal")
    split_test: float = Field(0.1, ge=0, le=1, alias="splitTest")
    split_seed: int | None = Field(None, alias="splitSeed")
    # random：按比例随机写划分；preserve：保留工作区已有 train|val|test（导入包迁入）
    split_mode: str = Field("random", alias="splitMode")

    model_config = {"populate_by_name": True}


class VersionClassOut(BaseModel):
    id: str
    name: str


class VersionOut(BaseModel):
    id: UUID
    dataset_id: UUID
    dataset_name: str | None = None
    name: str
    parent_id: UUID | None
    classes: list[VersionClassOut]
    enabled_annotation_types: list[Any]
    member_sources: list[Any]
    change_summary: dict[str, Any] | None
    created_by: str
    created_by_username: str | None = None
    note: str | None
    created_at: datetime
    entry_count: int = 0

    model_config = {"from_attributes": True}


def _normalize_version_classes(raw: Any) -> list[VersionClassOut]:
    """发版快照 [{id, name}]。"""
    out: list[VersionClassOut] = []
    if not isinstance(raw, list):
        return out
    for item in raw:
        if isinstance(item, dict) and item.get("id") and item.get("name") is not None:
            out.append(
                VersionClassOut(id=str(item["id"]), name=str(item["name"]))
            )
    return out


def _out(
    v: DatasetVersion,
    *,
    dataset_name: str | None = None,
    created_by_username: str | None = None,
) -> VersionOut:
    entries = (v.manifest or {}).get("entries") or []
    return VersionOut(
        id=v.id,
        dataset_id=v.dataset_id,
        dataset_name=dataset_name,
        name=v.name,
        parent_id=v.parent_id,
        classes=_normalize_version_classes(v.classes),
        enabled_annotation_types=list(v.enabled_annotation_types or []),
        member_sources=list(v.member_sources or []),
        change_summary=v.change_summary,
        created_by=v.created_by,
        created_by_username=created_by_username,
        note=v.note,
        created_at=v.created_at,
        entry_count=len(entries),
    )


def _outs(
    db: Session,
    rows: list[DatasetVersion],
    dataset_names: dict[UUID, str] | None = None,
) -> list[VersionOut]:
    names = usernames_for_ids(db, [v.created_by for v in rows if v.created_by])
    ds_names = dataset_names or {}
    missing = {v.dataset_id for v in rows if v.dataset_id not in ds_names}
    if missing:
        for ds in db.scalars(select(Dataset).where(Dataset.id.in_(missing))).all():
            ds_names[ds.id] = ds.name
    return [
        _out(
            v,
            dataset_name=ds_names.get(v.dataset_id),
            created_by_username=names.get(v.created_by),
        )
        for v in rows
    ]


@router.get("/datasets/{dataset_id}/member-sources")
def workspace_member_sources(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> list[dict[str, Any]]:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return build_member_sources(db, dataset_id)


@router.post(
    "/datasets/{dataset_id}/versions",
    response_model=VersionOut,
    status_code=201,
)
def create_version(
    dataset_id: UUID,
    body: PublishIn,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> VersionOut:
    ver = publish_version(
        db,
        dataset_id=dataset_id,
        name=body.name,
        user_id=user.id,
        note=body.note,
        parent_id=body.parent_id,
        split_train=body.split_train,
        split_val=body.split_val,
        split_test=body.split_test,
        split_seed=body.split_seed,
        split_mode=body.split_mode,
    )
    ds = db.get(Dataset, dataset_id)
    from app.services.system_events import record_audit

    record_audit(
        action="version.publish",
        summary=f"发版「{ver.name}」← 数据集「{(ds.name if ds else dataset_id)}」",
        project_id=ds.project_id if ds else None,
        actor_user_id=user.id,
        resource_type="dataset_version",
        resource_id=ver.id,
        detail={"dataset_id": str(dataset_id), "version_name": ver.name},
    )
    return _outs(db, [ver], {dataset_id: ds.name} if ds else None)[0]


class VersionsPage(BaseModel):
    items: list[VersionOut]
    total: int
    limit: int
    offset: int


@router.get("/datasets/{dataset_id}/versions", response_model=VersionsPage)
def list_versions(
    dataset_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VersionsPage:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    base = select(DatasetVersion).where(DatasetVersion.dataset_id == dataset_id)
    total = int(
        db.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    rows = list(
        db.scalars(
            base.order_by(DatasetVersion.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return VersionsPage(
        items=_outs(db, rows, {ds.id: ds.name}),
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/projects/{project_id}/versions", response_model=VersionsPage)
def list_project_versions(
    project_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    dataset_id: Annotated[UUID | None, Query()] = None,
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
) -> VersionsPage:
    """项目内全部数据集的版本（可按 dataset_id 过滤），按发版时间倒序。分页（D14）。"""
    project = db.get(Project, project_id)
    if project is None:
        raise NotFoundError("项目不存在")
    m = get_membership(db, project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")

    ds_q = select(Dataset).where(Dataset.project_id == project_id)
    if dataset_id is not None:
        ds_q = ds_q.where(Dataset.id == dataset_id)
    datasets = list(db.scalars(ds_q).all())
    if dataset_id is not None and not datasets:
        raise NotFoundError("数据集不存在或不属于本项目")
    if not datasets:
        return VersionsPage(items=[], total=0, limit=limit, offset=offset)

    ds_ids = [d.id for d in datasets]
    ds_names = {d.id: d.name for d in datasets}
    base = select(DatasetVersion).where(DatasetVersion.dataset_id.in_(ds_ids))
    total = int(
        db.scalar(select(func.count()).select_from(base.subquery())) or 0
    )
    rows = list(
        db.scalars(
            base.order_by(DatasetVersion.created_at.desc())
            .offset(offset)
            .limit(limit)
        ).all()
    )
    return VersionsPage(
        items=_outs(db, rows, ds_names),
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/versions/{version_id}", response_model=VersionOut)
def get_version(
    version_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> VersionOut:
    v = db.get(DatasetVersion, version_id)
    if v is None:
        raise NotFoundError("版本不存在")
    ds = db.get(Dataset, v.dataset_id)
    assert ds is not None
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return _outs(db, [v], {ds.id: ds.name})[0]


class VersionManifestStatusCounts(BaseModel):
    all: int = 0
    none: int = 0
    draft: int = 0  # 已废弃，恒 0
    in_review: int = 0
    rejected: int = 0
    ready: int = 0
    submitted: int = 0  # 兼容 = ready


class VersionManifestPage(BaseModel):
    entries: list[Any]
    total: int
    limit: int
    offset: int
    status_counts: VersionManifestStatusCounts


def _manifest_entry_status(entry: dict[str, Any]) -> str:
    from app.services.ann_status import coerce_ann_status

    st = entry.get("annotationStatus") or entry.get("annotation_status")
    norm = coerce_ann_status(str(st) if st else None)
    if norm == "ready":
        return "ready"
    if norm == "in_review":
        return "in_review"
    if norm == "rejected":
        return "rejected"
    items = ((entry.get("shapes") or {}).get("items")) or []
    if items:
        # 历史快照 draft/未知 → 按有框计为就绪展示
        return "ready"
    return "none"


@router.get("/versions/{version_id}/manifest", response_model=VersionManifestPage)
def get_manifest(
    version_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    limit: Annotated[int, Query(ge=1, le=200)] = 60,
    offset: Annotated[int, Query(ge=0)] = 0,
    focus_asset_id: Annotated[str | None, Query()] = None,
    ann_status: Annotated[
        Literal[
            "all",
            "none",
            "in_review",
            "rejected",
            "ready",
            "submitted",
            "draft",
        ],
        Query(),
    ] = "all",
) -> VersionManifestPage:
    """版本快照条目分页（D14）。manifest 仍存整包 JSON，响应只切一页。"""
    v = db.get(DatasetVersion, version_id)
    if v is None:
        raise NotFoundError("版本不存在")
    ds = db.get(Dataset, v.dataset_id)
    assert ds is not None
    m = get_membership(db, ds.project_id, user.id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    raw_entries = list((v.manifest or {}).get("entries") or [])
    counts = VersionManifestStatusCounts()
    want = "ready" if ann_status == "submitted" else ann_status
    if want == "draft":
        want = "none"  # 已废弃
    filtered: list[Any] = []
    for e in raw_entries:
        if not isinstance(e, dict):
            continue
        key = _manifest_entry_status(e)
        counts.all += 1
        if key == "none":
            counts.none += 1
        elif key == "rejected":
            counts.rejected += 1
        elif key == "in_review":
            counts.in_review += 1
        else:
            counts.ready += 1
            counts.submitted += 1
        if want != "all" and key != want:
            continue
        filtered.append(e)
    total = len(filtered)
    page_offset = offset
    if focus_asset_id:
        focus_idx = next(
            (
                i
                for i, e in enumerate(filtered)
                if str(e.get("assetId") or e.get("asset_id") or "")
                == focus_asset_id
            ),
            None,
        )
        if focus_idx is not None:
            page_offset = (focus_idx // limit) * limit
    page = filtered[page_offset : page_offset + limit]
    return VersionManifestPage(
        entries=page,
        total=total,
        limit=limit,
        offset=page_offset,
        status_counts=counts,
    )


class ApplyToWorkspaceOut(BaseModel):
    added: int
    overwritten: int
    skipped: int
    entryCount: int
    dataset_id: UUID


@router.post(
    "/versions/{version_id}/apply-to-workspace",
    response_model=ApplyToWorkspaceOut,
)
def apply_to_workspace(
    version_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
) -> ApplyToWorkspaceOut:
    v = db.get(DatasetVersion, version_id)
    if v is None:
        raise NotFoundError("版本不存在")
    stats = apply_version_to_workspace(
        db, version_id=version_id, user_id=user.id
    )
    return ApplyToWorkspaceOut(
        added=stats["added"],
        overwritten=stats["overwritten"],
        skipped=stats["skipped"],
        entryCount=stats["entryCount"],
        dataset_id=v.dataset_id,
    )


class ExportJobOut(BaseModel):
    job_id: UUID
    version_id: UUID
    status: str


def _version_for_member(
    db: Session, version_id: UUID, user_id: str
) -> tuple[DatasetVersion, Dataset]:
    v = db.get(DatasetVersion, version_id)
    if v is None:
        raise NotFoundError("版本不存在")
    ds = db.get(Dataset, v.dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    m = get_membership(db, ds.project_id, user_id)
    if m is None:
        raise ForbiddenError("不是项目成员")
    return v, ds


class ExportIn(BaseModel):
    profile: str = Field(default="detect", description="detect|segment|obb|pose|classify")


@router.post(
    "/versions/{version_id}/export",
    response_model=ExportJobOut,
    status_code=202,
)
def start_yolo_export(
    version_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    jobs: Annotated[JobService, Depends(get_job_service)],
    body: ExportIn | None = None,
) -> ExportJobOut:
    """入队 YOLO zip 导出；立即返回 job_id，完成后 GET .../export/download?profile=。"""
    v, ds = _version_for_member(db, version_id, user.id)
    profile = normalize_export_profile((body or ExportIn()).profile)
    job = jobs.enqueue(
        db,
        "yolo_export",
        {
            "version_id": str(v.id),
            "profile": profile,
            "requested_by": user.id,
        },
        project_id=ds.project_id,
        created_by=user.id,
    )
    logger.info(
        "yolo_export_enqueued version_id=%s profile=%s job_id=%s user_id=%s",
        v.id,
        profile,
        job.id,
        user.id,
    )
    from app.services.system_events import record_audit

    record_audit(
        action="version.export.start",
        summary=f"启动导出版本「{v.name}」（{profile}）",
        project_id=ds.project_id,
        actor_user_id=user.id,
        resource_type="dataset_version",
        resource_id=v.id,
        detail={"job_id": str(job.id), "profile": profile},
    )
    return ExportJobOut(job_id=job.id, version_id=v.id, status=job.status)


@router.get("/versions/{version_id}/export/download")
def download_yolo_export(
    version_id: UUID,
    user: Annotated[CurrentUser, Depends(get_current_user)],
    db: Annotated[Session, Depends(get_db)],
    profile: Annotated[str, Query()] = "detect",
) -> Response:
    """下载已生成的 YOLO zip；尚未导出或产物缺失时 404。"""
    v, ds = _version_for_member(db, version_id, user.id)
    prof = normalize_export_profile(profile)
    key = export_storage_key(ds.project_id, v.id, prof)
    backend = get_default_write_backend()
    download_name = f"{ds.name}_{v.name}_{prof}.zip"

    # 优先用本版本 + 任务类型最近一次成功导出的 backend/key/文件名
    for j in db.scalars(
        select(Job)
        .where(Job.job_type == "yolo_export", Job.status == "succeeded")
        .order_by(Job.finished_at.desc().nullslast(), Job.created_at.desc())
        .limit(100)
    ).all():
        payload = j.payload or {}
        result = j.result if isinstance(j.result, dict) else {}
        if str(payload.get("version_id")) != str(v.id) and str(
            result.get("versionId")
        ) != str(v.id):
            continue
        job_profile = normalize_export_profile(
            payload.get("profile") or result.get("profile") or "detect"
        )
        if job_profile != prof:
            continue
        backend = str(result.get("storageBackend") or backend)
        key = str(result.get("storageKey") or key)
        if result.get("downloadName"):
            download_name = str(result["downloadName"])
        break

    store = get_blob_store(backend)
    if not store.exists(key):
        raise NotFoundError("尚未导出或导出文件不存在，请先触发导出")

    body = b"".join(store.get(key))
    logger.info(
        "yolo_export_download version_id=%s profile=%s bytes=%s key=%s",
        version_id,
        prof,
        len(body),
        key,
    )
    return Response(
        content=body,
        media_type="application/zip",
        headers={
            "Content-Disposition": content_disposition_attachment(download_name),
        },
    )
