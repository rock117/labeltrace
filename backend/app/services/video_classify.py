"""视频分类时间段：CRUD 与采样入集。"""

from __future__ import annotations

import tempfile
from pathlib import Path
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.logging import bind_context, get_logger, reset_context
from app.db.session import SessionLocal
from app.media.ffmpeg import extract_frames_interval_range_ms
from app.models.annotation import Annotation
from app.models.asset import Asset
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.models.project_class import ProjectClass
from app.models.video_classify_segment import VideoClassifySegment
from app.services.assignment import default_owner_assignee_id
from app.services.assets import _sha256, _storage_key
from app.storage.factory import get_blob_store, get_default_write_backend

logger = get_logger("labeltrace.video_classify")

INTERNAL_FORMAT = "xyxy_abs"


def _ensure_dataset_classification(ds: Dataset) -> None:
    enabled = list(ds.enabled_annotation_types or [])
    if "classification" not in enabled:
        raise ValidationAppError("数据集未启用整图分类，无法使用视频分类")


def _ranges_overlap(a0: int, a1: int, b0: int, b1: int) -> bool:
    """半开区间 [start, end) 是否相交。"""
    return a0 < b1 and b0 < a1


def _validate_range(
    *,
    start_ms: int,
    end_ms: int,
    video: Asset,
) -> None:
    if start_ms < 0 or end_ms <= start_ms:
        raise ValidationAppError("时间段无效：须满足 0 ≤ start_ms < end_ms")
    if video.duration_ms is not None and end_ms > int(video.duration_ms) + 1:
        raise ValidationAppError("时间段超出视频时长")


def assert_no_overlap(
    db: Session,
    *,
    dataset_id: UUID,
    video_asset_id: UUID,
    start_ms: int,
    end_ms: int,
    exclude_id: UUID | None = None,
) -> None:
    rows = list(
        db.scalars(
            select(VideoClassifySegment).where(
                VideoClassifySegment.dataset_id == dataset_id,
                VideoClassifySegment.video_asset_id == video_asset_id,
            )
        ).all()
    )
    for row in rows:
        if exclude_id and row.id == exclude_id:
            continue
        if _ranges_overlap(start_ms, end_ms, row.start_ms, row.end_ms):
            raise ConflictError(
                "与已有时间段重叠，请调整起止时间",
                details={"conflict_segment_id": str(row.id)},
            )


def list_segments(
    db: Session,
    *,
    dataset_id: UUID,
    video_asset_id: UUID | None = None,
) -> list[VideoClassifySegment]:
    q = select(VideoClassifySegment).where(
        VideoClassifySegment.dataset_id == dataset_id
    )
    if video_asset_id is not None:
        q = q.where(VideoClassifySegment.video_asset_id == video_asset_id)
    q = q.order_by(
        VideoClassifySegment.video_asset_id,
        VideoClassifySegment.start_ms,
    )
    return list(db.scalars(q).all())


def create_segment(
    db: Session,
    *,
    dataset_id: UUID,
    video_asset_id: UUID,
    class_id: UUID,
    start_ms: int,
    end_ms: int,
    interval_ms: int,
    max_frames: int | None,
    user_id: str,
    enqueue_job,
) -> VideoClassifySegment:
    del enqueue_job  # 创建时不入队；采样单独触发
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _ensure_dataset_classification(ds)
    video = db.get(Asset, video_asset_id)
    if video is None or video.project_id != ds.project_id:
        raise NotFoundError("视频不存在或不属于本项目")
    if video.media_kind != "video":
        raise ValidationAppError("只能对视频创建分类时间段")
    pc = db.get(ProjectClass, class_id)
    if pc is None or pc.project_id != ds.project_id:
        raise ValidationAppError("类别不属于本项目")
    _validate_range(start_ms=start_ms, end_ms=end_ms, video=video)
    if interval_ms < 1:
        raise ValidationAppError("interval_ms 必须 >= 1")
    if max_frames is not None and max_frames < 1:
        raise ValidationAppError("max_frames 必须 >= 1")
    assert_no_overlap(
        db,
        dataset_id=dataset_id,
        video_asset_id=video_asset_id,
        start_ms=start_ms,
        end_ms=end_ms,
    )
    row = VideoClassifySegment(
        dataset_id=dataset_id,
        video_asset_id=video_asset_id,
        class_id=class_id,
        start_ms=start_ms,
        end_ms=end_ms,
        interval_ms=interval_ms,
        max_frames=max_frames,
        status="draft",
        stats={},
        created_by=user_id,
    )
    db.add(row)
    db.commit()
    db.refresh(row)
    logger.info(
        "video_classify_segment_created segment_id=%s dataset_id=%s video_id=%s",
        row.id,
        dataset_id,
        video_asset_id,
    )
    return row


def update_segment(
    db: Session,
    *,
    segment_id: UUID,
    user_id: str,
    class_id: UUID | None = None,
    start_ms: int | None = None,
    end_ms: int | None = None,
    interval_ms: int | None = None,
    max_frames: int | None = None,
    max_frames_set: bool = False,
) -> VideoClassifySegment:
    row = db.get(VideoClassifySegment, segment_id)
    if row is None:
        raise NotFoundError("分类时间段不存在")
    if row.status == "sampling":
        raise ConflictError("采样进行中，无法修改")
    if row.status == "ready":
        raise ConflictError("已采样入集的时间段不可修改，请新建段")
    ds = db.get(Dataset, row.dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _ensure_dataset_classification(ds)
    video = db.get(Asset, row.video_asset_id)
    if video is None:
        raise NotFoundError("源视频已删除")

    next_class = class_id if class_id is not None else row.class_id
    next_start = start_ms if start_ms is not None else row.start_ms
    next_end = end_ms if end_ms is not None else row.end_ms
    next_interval = interval_ms if interval_ms is not None else row.interval_ms
    next_max = max_frames if max_frames_set else row.max_frames

    if class_id is not None:
        pc = db.get(ProjectClass, class_id)
        if pc is None or pc.project_id != ds.project_id:
            raise ValidationAppError("类别不属于本项目")
    _validate_range(start_ms=next_start, end_ms=next_end, video=video)
    if next_interval < 1:
        raise ValidationAppError("interval_ms 必须 >= 1")
    if next_max is not None and next_max < 1:
        raise ValidationAppError("max_frames 必须 >= 1")
    assert_no_overlap(
        db,
        dataset_id=row.dataset_id,
        video_asset_id=row.video_asset_id,
        start_ms=next_start,
        end_ms=next_end,
        exclude_id=row.id,
    )
    row.class_id = next_class
    row.start_ms = next_start
    row.end_ms = next_end
    row.interval_ms = next_interval
    row.max_frames = next_max
    if row.status == "failed":
        row.status = "draft"
        row.error_message = None
    db.commit()
    db.refresh(row)
    logger.info(
        "video_classify_segment_updated segment_id=%s user_id=%s",
        row.id,
        user_id,
    )
    return row


def delete_segment(db: Session, *, segment_id: UUID, user_id: str) -> None:
    row = db.get(VideoClassifySegment, segment_id)
    if row is None:
        raise NotFoundError("分类时间段不存在")
    if row.status == "sampling":
        raise ConflictError("采样进行中，无法删除")
    if row.status == "ready":
        raise ConflictError("已采样入集的时间段不可删除")
    db.delete(row)
    db.commit()
    logger.info(
        "video_classify_segment_deleted segment_id=%s user_id=%s",
        segment_id,
        user_id,
    )


def enqueue_sample(
    db: Session,
    *,
    segment_id: UUID,
    user_id: str,
    enqueue_job,
) -> VideoClassifySegment:
    row = db.get(VideoClassifySegment, segment_id)
    if row is None:
        raise NotFoundError("分类时间段不存在")
    ds = db.get(Dataset, row.dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _ensure_dataset_classification(ds)
    if row.status == "sampling":
        raise ConflictError("采样已在进行中")
    if row.status == "ready":
        raise ConflictError("该段已采样入集")
    row.status = "sampling"
    row.error_message = None
    job = enqueue_job(
        db,
        "video_classify_sample",
        {"segment_id": str(row.id)},
    )
    row.job_id = job.id
    db.commit()
    db.refresh(row)
    logger.info(
        "video_classify_sample_enqueued segment_id=%s job_id=%s user_id=%s",
        row.id,
        job.id,
        user_id,
    )
    return row


def run_video_classify_sample(segment_id: UUID) -> dict[str, Any]:
    """Job handler：时段抽帧 → 入集 → 单条 classification。"""
    tokens = bind_context(job_id=str(segment_id))
    db = SessionLocal()
    work_dir: Path | None = None
    try:
        seg = db.get(VideoClassifySegment, segment_id)
        if seg is None:
            raise RuntimeError(f"分类时间段不存在: {segment_id}")
        seg.status = "sampling"
        db.commit()

        ds = db.get(Dataset, seg.dataset_id)
        video = db.get(Asset, seg.video_asset_id)
        if ds is None or video is None:
            raise RuntimeError("数据集或源视频已删除")
        if "classification" not in list(ds.enabled_annotation_types or []):
            raise RuntimeError("数据集未启用整图分类")

        # 读完元数据后关闭会话再跑 ffmpeg
        project_id = video.project_id
        storage_backend = video.storage_backend
        storage_key = video.storage_key
        filename = video.filename
        video_id = video.id
        dataset_id = seg.dataset_id
        class_id = seg.class_id
        start_ms = seg.start_ms
        end_ms = seg.end_ms
        interval_ms = seg.interval_ms
        max_frames = seg.max_frames
        created_by = seg.created_by
        db.close()

        video_store = get_blob_store(storage_backend)
        ext = Path(filename).suffix or ".mp4"
        work_dir = Path(tempfile.mkdtemp(prefix="lt-vcls-"))
        with video_store.local_file(storage_key, suffix=ext) as video_path:
            frames = extract_frames_interval_range_ms(
                video_path,
                start_ms=start_ms,
                end_ms=end_ms,
                interval_ms=interval_ms,
                out_dir=work_dir,
                max_frames=max_frames,
            )

        write_db = SessionLocal()
        try:
            seg2 = write_db.get(VideoClassifySegment, segment_id)
            if seg2 is None:
                raise RuntimeError("分类时间段在采样中被删除")
            assignee = default_owner_assignee_id(
                write_db, project_id, created_by
            )
            backend = get_default_write_backend()
            store = get_blob_store(backend)
            created = 0
            for fr in frames:
                jpg = fr.path.read_bytes()
                digest = _sha256(jpg)
                key = _storage_key(project_id, digest, ".jpg")
                if not store.exists(key):
                    store.put(key, jpg, content_type="image/jpeg")
                # 同段同帧可重跑复用；内容哈希相同的不同帧仍各建 Asset（与抽帧一致）
                existing = write_db.scalar(
                    select(Asset).where(
                        Asset.classify_segment_id == segment_id,
                        Asset.media_kind == "frame",
                        Asset.frame_index == fr.frame_index,
                    )
                )
                if existing is not None:
                    asset = existing
                else:
                    asset = Asset(
                        project_id=project_id,
                        media_kind="frame",
                        parent_video_id=video_id,
                        frame_index=fr.frame_index,
                        classify_segment_id=segment_id,
                        library_id=None,
                        library_visible=False,
                        origin="extract",
                        content_hash=digest,
                        storage_backend=backend,
                        storage_key=key,
                        filename=f"vcls_{start_ms}_{fr.frame_index}.jpg",
                        mime="image/jpeg",
                        size_bytes=len(jpg),
                    )
                    write_db.add(asset)
                    write_db.flush()
                member = write_db.get(DatasetAsset, (dataset_id, asset.id))
                if member is None:
                    write_db.add(
                        DatasetAsset(
                            dataset_id=dataset_id,
                            asset_id=asset.id,
                            split="unassigned",
                            assignee_user_id=assignee,
                        )
                    )
                ann = write_db.scalar(
                    select(Annotation).where(
                        Annotation.dataset_id == dataset_id,
                        Annotation.asset_id == asset.id,
                    )
                )
                shapes = {
                    "format": INTERNAL_FORMAT,
                    "items": [
                        {
                            "type": "classification",
                            "classId": str(class_id),
                        }
                    ],
                }
                if ann is None:
                    write_db.add(
                        Annotation(
                            dataset_id=dataset_id,
                            asset_id=asset.id,
                            shapes=shapes,
                            status="submitted",
                            updated_by=created_by,
                        )
                    )
                else:
                    ann.shapes = shapes
                    ann.status = "submitted"
                    ann.updated_by = created_by
                write_db.flush()
                created += 1
            seg2.status = "ready"
            seg2.stats = {
                "sampled_count": created,
                "interval_ms": interval_ms,
                "start_ms": start_ms,
                "end_ms": end_ms,
            }
            seg2.error_message = None
            write_db.commit()
            logger.info(
                "video_classify_sample_done segment_id=%s created=%s",
                segment_id,
                created,
            )
            return {
                "segment_id": str(segment_id),
                "sampled_count": created,
            }
        except Exception:
            write_db.rollback()
            raise
        finally:
            write_db.close()
    except Exception as exc:
        logger.exception("video_classify_sample_failed segment_id=%s", segment_id)
        err_db = SessionLocal()
        try:
            seg = err_db.get(VideoClassifySegment, segment_id)
            if seg is not None:
                seg.status = "failed"
                seg.error_message = str(exc)[:2000]
                err_db.commit()
        finally:
            err_db.close()
        raise
    finally:
        reset_context(tokens)
        if work_dir is not None:
            try:
                for p in work_dir.glob("*"):
                    p.unlink(missing_ok=True)
                work_dir.rmdir()
            except OSError:
                logger.warning("video_classify_temp_cleanup_failed path=%s", work_dir)
        try:
            db.close()
        except Exception:
            pass
