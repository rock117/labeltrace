"""视频分类时间段：CRUD 与采样并加入数据集。"""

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
from app.media.ffmpeg import extract_frames_stride_range_ms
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


def _normalize_class_ids(
    db: Session,
    *,
    project_id: UUID,
    class_ids: list[UUID] | None,
    class_id: UUID | None,
) -> list[UUID]:
    """去重保序。class_ids 优先；否则退回单个 class_id。至少 1 个且都属于本项目。"""
    if class_ids is not None:
        raw = list(class_ids)
    elif class_id is not None:
        raw = [class_id]
    else:
        raw = []
    out: list[UUID] = []
    seen: set[UUID] = set()
    for cid in raw:
        if cid in seen:
            continue
        seen.add(cid)
        pc = db.get(ProjectClass, cid)
        if pc is None or pc.project_id != project_id:
            raise ValidationAppError("类别不属于本项目")
        out.append(cid)
    if not out:
        raise ValidationAppError("至少选择一个类别")
    return out


def _assign_classes(row: VideoClassifySegment, class_ids: list[UUID]) -> None:
    row.class_ids = [str(cid) for cid in class_ids]
    row.class_id = class_ids[0]


def segment_class_uuid_list(row: VideoClassifySegment) -> list[UUID]:
    raw = list(row.class_ids or [])
    if not raw and row.class_id is not None:
        return [row.class_id]
    out: list[UUID] = []
    for item in raw:
        out.append(item if isinstance(item, UUID) else UUID(str(item)))
    return out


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
    class_id: UUID | None = None,
    class_ids: list[UUID] | None = None,
    start_ms: int,
    end_ms: int,
    frame_stride: int,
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
    ids = _normalize_class_ids(
        db,
        project_id=ds.project_id,
        class_ids=class_ids,
        class_id=class_id,
    )
    _validate_range(start_ms=start_ms, end_ms=end_ms, video=video)
    if frame_stride < 1:
        raise ValidationAppError("frame_stride 必须 >= 1")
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
        class_id=ids[0],
        class_ids=[str(cid) for cid in ids],
        start_ms=start_ms,
        end_ms=end_ms,
        frame_stride=frame_stride,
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
    class_ids: list[UUID] | None = None,
    start_ms: int | None = None,
    end_ms: int | None = None,
    frame_stride: int | None = None,
) -> VideoClassifySegment:
    row = db.get(VideoClassifySegment, segment_id)
    if row is None:
        raise NotFoundError("分类时间段不存在")
    if row.status == "sampling":
        raise ConflictError("采样进行中，无法修改")
    if row.status == "ready":
        raise ConflictError("已采样并加入数据集的时间段不可修改，请新建段")
    ds = db.get(Dataset, row.dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _ensure_dataset_classification(ds)
    video = db.get(Asset, row.video_asset_id)
    if video is None:
        raise NotFoundError("源视频已删除")

    next_start = start_ms if start_ms is not None else row.start_ms
    next_end = end_ms if end_ms is not None else row.end_ms
    next_stride = frame_stride if frame_stride is not None else row.frame_stride
    next_ids: list[UUID] | None = None
    if class_ids is not None or class_id is not None:
        next_ids = _normalize_class_ids(
            db,
            project_id=ds.project_id,
            class_ids=class_ids,
            class_id=class_id,
        )
    _validate_range(start_ms=next_start, end_ms=next_end, video=video)
    if next_stride < 1:
        raise ValidationAppError("frame_stride 必须 >= 1")
    assert_no_overlap(
        db,
        dataset_id=row.dataset_id,
        video_asset_id=row.video_asset_id,
        start_ms=next_start,
        end_ms=next_end,
        exclude_id=row.id,
    )
    if next_ids is not None:
        _assign_classes(row, next_ids)
    row.start_ms = next_start
    row.end_ms = next_end
    row.frame_stride = next_stride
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
        raise ConflictError("已采样并加入数据集的时间段不可删除")
    from app.db.soft_delete import mark_deleted

    mark_deleted(row, user_id)
    db.commit()
    logger.info(
        "video_classify_segment_deleted segment_id=%s user_id=%s",
        segment_id,
        user_id,
    )


def estimate_segment_frames(
    *,
    start_ms: int,
    end_ms: int,
    frame_stride: int,
    fps: float | None,
) -> int | None:
    """按时长与 fps 粗估段内抽帧数；与 ffmpeg 时段+stride 同量级，非精确。

    缺 fps 或非法区间时返回 None（禁止瞎猜）。
    """
    if fps is None or fps <= 0:
        return None
    stride = max(1, int(frame_stride))
    dur_ms = int(end_ms) - int(start_ms)
    if dur_ms <= 0:
        return 0
    n = max(1, int(round((dur_ms / 1000.0) * float(fps))))
    return max(1, (n + stride - 1) // stride)


def estimate_sample_for_video(
    db: Session,
    *,
    dataset_id: UUID,
    video_asset_id: UUID,
    frame_stride: int | None = None,
) -> dict[str, Any]:
    """预估该视频下 draft|failed 段的采样帧数。

    frame_stride 若提供：按该步长预估（与批量入库写回一致）；否则用各段已存步长。
    """
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _ensure_dataset_classification(ds)
    video = db.get(Asset, video_asset_id)
    if video is None or video.project_id != ds.project_id:
        raise NotFoundError("视频不存在或不属于本项目")
    if video.media_kind != "video":
        raise ValidationAppError("只能对视频预估分类采样")
    if frame_stride is not None and frame_stride < 1:
        raise ValidationAppError("frame_stride 必须 >= 1")

    rows = [
        r
        for r in list_segments(
            db, dataset_id=dataset_id, video_asset_id=video_asset_id
        )
        if r.status in ("draft", "failed")
    ]
    fps = float(video.fps) if video.fps is not None else None
    items: list[dict[str, Any]] = []
    total = 0
    estimable = True
    for row in rows:
        stride = frame_stride if frame_stride is not None else row.frame_stride
        est = estimate_segment_frames(
            start_ms=row.start_ms,
            end_ms=row.end_ms,
            frame_stride=stride,
            fps=fps,
        )
        if est is None:
            estimable = False
        else:
            total += est
        items.append(
            {
                "segment_id": row.id,
                "status": row.status,
                "start_ms": row.start_ms,
                "end_ms": row.end_ms,
                "frame_stride": stride,
                "estimated_frames": est,
            }
        )
    return {
        "dataset_id": dataset_id,
        "video_asset_id": video_asset_id,
        "fps": fps,
        "draft_count": len(rows),
        "estimable": estimable and len(rows) > 0,
        "estimated_total": total if (estimable and len(rows) > 0) else None,
        "items": items,
    }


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
        raise ConflictError("该段已采样并加入数据集")
    row.status = "sampling"
    row.error_message = None
    job = enqueue_job(
        db,
        "video_classify_sample",
        {"segment_id": str(row.id)},
        project_id=ds.project_id,
        created_by=user_id,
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


def enqueue_sample_drafts(
    db: Session,
    *,
    dataset_id: UUID,
    video_asset_id: UUID,
    user_id: str,
    enqueue_job,
    frame_stride: int | None = None,
) -> dict[str, Any]:
    """范围入队：该数据集+视频下全部 draft|failed 段各入一个 sample job。"""
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    _ensure_dataset_classification(ds)
    video = db.get(Asset, video_asset_id)
    if video is None or video.project_id != ds.project_id:
        raise NotFoundError("视频不存在或不属于本项目")
    if video.media_kind != "video":
        raise ValidationAppError("只能对视频批量采样")
    if frame_stride is not None and frame_stride < 1:
        raise ValidationAppError("frame_stride 必须 >= 1")

    rows = list_segments(
        db, dataset_id=dataset_id, video_asset_id=video_asset_id
    )
    skipped_ready = 0
    skipped_sampling = 0
    targets: list[VideoClassifySegment] = []
    for row in rows:
        if row.status == "ready":
            skipped_ready += 1
            continue
        if row.status == "sampling":
            skipped_sampling += 1
            continue
        if row.status not in ("draft", "failed"):
            continue
        targets.append(row)

    enqueued_rows: list[VideoClassifySegment] = []
    for row in targets:
        if frame_stride is not None:
            row.frame_stride = frame_stride
        row.status = "sampling"
        row.error_message = None
        job = enqueue_job(
            db,
            "video_classify_sample",
            {"segment_id": str(row.id)},
            project_id=ds.project_id,
            created_by=user_id,
        )
        row.job_id = job.id
        enqueued_rows.append(row)

    if enqueued_rows:
        db.commit()
        for row in enqueued_rows:
            db.refresh(row)
        from app.services.system_events import record_audit

        record_audit(
            action="video_classify.sample_drafts",
            summary=(
                f"批量确认入库分类段 {len(enqueued_rows)} 条"
                f"（数据集 {ds.name}）"
            ),
            project_id=ds.project_id,
            actor_user_id=user_id,
            resource_type="dataset",
            resource_id=dataset_id,
            detail={
                "video_asset_id": str(video_asset_id),
                "enqueued": len(enqueued_rows),
                "frame_stride": frame_stride,
                "skipped_ready": skipped_ready,
                "skipped_sampling": skipped_sampling,
            },
        )
    logger.info(
        "video_classify_sample_drafts dataset_id=%s video_id=%s enqueued=%s",
        dataset_id,
        video_asset_id,
        len(enqueued_rows),
    )
    return {
        "enqueued": len(enqueued_rows),
        "skipped_ready": skipped_ready,
        "skipped_sampling": skipped_sampling,
        "items": enqueued_rows,
    }


def run_video_classify_sample(segment_id: UUID) -> dict[str, Any]:
    """Job handler：时段抽帧 → 加入数据集 → 每类一条 classification。"""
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
        class_ids = segment_class_uuid_list(seg)
        start_ms = seg.start_ms
        end_ms = seg.end_ms
        frame_stride = seg.frame_stride
        created_by = seg.created_by
        db.close()

        video_store = get_blob_store(storage_backend)
        ext = Path(filename).suffix or ".mp4"
        work_dir = Path(tempfile.mkdtemp(prefix="lt-vcls-"))
        with video_store.local_file(storage_key, suffix=ext) as video_path:
            frames = extract_frames_stride_range_ms(
                video_path,
                start_ms=start_ms,
                end_ms=end_ms,
                stride=frame_stride,
                out_dir=work_dir,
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
                        created_by=created_by,
                    )
                    write_db.add(asset)
                    write_db.flush()
                from app.services.assignment import apply_assignee

                member = write_db.get(DatasetAsset, (dataset_id, asset.id))
                if member is None:
                    row = DatasetAsset(
                        dataset_id=dataset_id,
                        asset_id=asset.id,
                        split="unassigned",
                    )
                    apply_assignee(
                        row,
                        assignee_user_id=assignee,
                        actor_user_id=created_by,
                    )
                    write_db.add(row)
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
                            "classId": str(cid),
                        }
                        for cid in class_ids
                    ],
                }
                if ann is None:
                    write_db.add(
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
                write_db.flush()
                created += 1
            seg2.status = "ready"
            seg2.stats = {
                "sampled_count": created,
                "frame_stride": frame_stride,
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
