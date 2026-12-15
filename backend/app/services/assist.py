"""标注台 AI 辅助：推理、建议持久化、采纳。"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import cv2
import numpy as np
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.assist.class_map import build_name_to_class_id, map_detection_class
from app.assist.grounding_dino_onnx import (
    default_prompt_from_class_names,
    is_grounding_xal_type,
)
from app.assist.providers.base import AssistProposal, ProviderContext
from app.assist.providers.registry import get_inference_provider
from app.annotation.registry import get_registry
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.db.soft_delete import mark_deleted
from app.jobs.pause import JobPaused
from app.jobs.service import job_cancel_requested, job_pause_requested
from app.models.annotation import Annotation
from app.models.asset import Asset
from app.models.assist_suggestion import AssistSuggestion
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.models.job import Job
from app.services.assist_catalog import ResolvedAssistWeight, resolve_assist_weight
from app.services.project_classes import class_id_set, list_classes
from app.storage.factory import get_blob_store

logger = get_logger("labeltrace.assist")


def _touch_assist_batch_job(
    job_id: UUID,
    *,
    progress: float,
    result: dict[str, Any],
) -> None:
    """短会话写进度；不跨推理持有连接。"""
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if job is None:
            return
        job.progress = min(0.99, max(0.0, progress))
        job.result = result
        db.commit()
    finally:
        db.close()


def _assist_batch_done_asset_ids(
    db: Session, *, dataset_id: UUID, job_id: UUID
) -> set[UUID]:
    """本任务已成功写出建议的素材（用于暂停/崩溃后手动恢复跳过）。"""
    rows = db.scalars(
        select(AssistSuggestion.asset_id).where(
            AssistSuggestion.dataset_id == dataset_id,
            AssistSuggestion.job_id == job_id,
            AssistSuggestion.is_deleted == 0,
        )
    ).all()
    return {UUID(str(a)) for a in rows}


def _decode_bgr(raw: bytes) -> np.ndarray:
    arr = np.frombuffer(raw, dtype=np.uint8)
    img = cv2.imdecode(arr, cv2.IMREAD_COLOR)
    if img is None:
        raise ValidationAppError("无法解码图像")
    return img


def load_asset_bgr(storage_backend: str, storage_key: str) -> np.ndarray:
    store = get_blob_store(storage_backend)
    local = store.try_local_path(storage_key)
    if local is not None:
        img = cv2.imread(str(local), cv2.IMREAD_COLOR)
        if img is None:
            raise ValidationAppError("无法读取本地图像")
        return img
    with store.local_file(storage_key, suffix=".bin") as path:
        img = cv2.imread(str(path), cv2.IMREAD_COLOR)
        if img is None:
            raw = path.read_bytes()
            return _decode_bgr(raw)
        return img


def _enabled_classes(db: Session, dataset_id: UUID) -> list[dict[str, Any]]:
    rows = list_classes(db, dataset_id)
    return [{"id": str(r.id), "name": r.name} for r in rows]


def _provider_ctx(resolved: ResolvedAssistWeight) -> ProviderContext:
    return ProviderContext(
        provider_id=resolved.provider or "local",
        kind=resolved.kind,
        model_id=resolved.model_id,
        display_name=resolved.display_name,
        options=dict(resolved.provider_options or {}),
        xal_type=resolved.xal_type,
        detect_path=resolved.detect_path,
        encoder_path=resolved.encoder_path,
        decoder_path=resolved.decoder_path,
    )


def _proposals_to_items(
    proposals: list[AssistProposal],
    name_to_id: dict[str, UUID],
    *,
    force_class_id: str | None = None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for p in proposals:
        if force_class_id is not None:
            cid_s: str | None = force_class_id
            hint = p.label_hint or ""
        elif p.class_id:
            cid_s = p.class_id
            hint = p.label_hint or ""
        else:
            cid, hint = map_detection_class(p.label_hint, name_to_id)
            cid_s = str(cid) if cid else None
        row: dict[str, Any] = {
            "type": p.type,
            "score": p.score,
            "labelHint": hint,
            "classId": cid_s,
        }
        if p.type == "polygon":
            row["points"] = p.points
        elif p.type == "obb":
            row["cx"] = p.cx
            row["cy"] = p.cy
            row["w"] = p.w
            row["h"] = p.h
            row["angle"] = p.angle
        elif p.type == "classification":
            pass
        else:
            row["type"] = "rect"
            row["bbox"] = p.bbox
        items.append(row)
    return items


def upsert_suggestion(
    db: Session,
    *,
    dataset_id: UUID,
    asset_id: UUID,
    source: str,
    items: list[dict[str, Any]],
    model_id: str,
    user_id: str,
    job_id: UUID | None = None,
) -> AssistSuggestion:
    row = db.scalar(
        select(AssistSuggestion).where(
            AssistSuggestion.dataset_id == dataset_id,
            AssistSuggestion.asset_id == asset_id,
        )
    )
    if row is None:
        row = AssistSuggestion(
            dataset_id=dataset_id,
            asset_id=asset_id,
            source=source,
            items=items,
            model_id=model_id,
            created_by=user_id,
            job_id=job_id,
        )
        db.add(row)
    else:
        row.source = source
        row.items = items
        row.model_id = model_id
        row.job_id = job_id
        row.updated_at = datetime.now(timezone.utc)
    db.commit()
    db.refresh(row)
    return row


def _resolve_detect_prompt(
    *,
    xal_type: str | None,
    prompt: str | None,
    class_names: list[str],
) -> str | None:
    """开放词汇须非空 prompt；空则用类名拼接；仍空则 4xx。闭集返回原值（可空）。"""
    text = (prompt or "").strip() or None
    if not is_grounding_xal_type(xal_type):
        return text
    if text:
        return text
    fallback = default_prompt_from_class_names(class_names)
    if fallback:
        return fallback
    raise ValidationAppError(
        "开放词汇检测需要文本提示；请填写 prompt，或先为数据集启用类别"
    )


def run_suggest_image(
    *,
    dataset_id: UUID,
    asset_id: UUID,
    user_id: str,
    conf: float,
    iou: float,
    model_id: str | None = None,
    prompt: str | None = None,
) -> AssistSuggestion:
    # 鉴权元数据 + 目录解析后立刻还连接，再加载权重/读图
    db = SessionLocal()
    try:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise NotFoundError("数据集不存在")
        member = db.get(DatasetAsset, (dataset_id, asset_id))
        if member is None:
            raise ValidationAppError("素材不是该数据集成员")
        asset = db.get(Asset, asset_id)
        if asset is None:
            raise NotFoundError("素材不存在")
        if asset.media_kind == "video":
            raise ValidationAppError("视频不可直接辅助，请对 frame/image 操作")
        resolved = resolve_assist_weight(db, kind="detect", model_id=model_id)
        classes = _enabled_classes(db, dataset_id)
        name_to_id = build_name_to_class_id(classes)
        class_names = [str(c.get("name") or "") for c in classes]
        prompt_resolved = _resolve_detect_prompt(
            xal_type=resolved.xal_type,
            prompt=prompt,
            class_names=class_names,
        )
        enabled_types = list(ds.enabled_annotation_types or ["rect"])
        backend = asset.storage_backend
        key = asset.storage_key
        db.close()
    except Exception:
        db.close()
        raise

    img = load_asset_bgr(backend, key)
    provider = get_inference_provider(_provider_ctx(resolved))
    proposals = provider.detect(
        img,
        conf=conf,
        iou=iou,
        enabled_types=enabled_types,
        prompt=prompt_resolved,
    )
    items = _proposals_to_items(proposals, name_to_id)
    db2 = SessionLocal()
    try:
        row = upsert_suggestion(
            db2,
            dataset_id=dataset_id,
            asset_id=asset_id,
            source="image",
            items=items,
            model_id=resolved.model_id,
            user_id=user_id,
        )
        logger.info(
            "assist_suggest_image dataset_id=%s asset_id=%s n=%s model_id=%s provider=%s",
            dataset_id,
            asset_id,
            len(items),
            resolved.model_id,
            resolved.provider,
        )
        return row
    finally:
        db2.close()


def run_suggest_click(
    *,
    dataset_id: UUID,
    asset_id: UUID,
    user_id: str,
    marks: list[dict[str, Any]],
    output: str,
    active_class_id: str | None,
    model_id: str | None = None,
) -> AssistSuggestion:
    db = SessionLocal()
    try:
        ds = db.get(Dataset, dataset_id)
        if ds is None:
            raise NotFoundError("数据集不存在")
        enabled = list(ds.enabled_annotation_types or ["rect"])
        member = db.get(DatasetAsset, (dataset_id, asset_id))
        if member is None:
            raise ValidationAppError("素材不是该数据集成员")
        asset = db.get(Asset, asset_id)
        if asset is None:
            raise NotFoundError("素材不存在")
        if asset.media_kind == "video":
            raise ValidationAppError("视频不可直接辅助")
        resolved = resolve_assist_weight(db, kind="segment", model_id=model_id)
        backend = asset.storage_backend
        key = asset.storage_key
        content_hash = asset.content_hash or ""
        db.close()
    except Exception:
        db.close()
        raise

    out = "polygon" if output == "polygon" and "polygon" in enabled else "rect"
    if out == "polygon" and "polygon" not in enabled:
        out = "rect"
    if out == "rect" and "rect" not in enabled and "polygon" in enabled:
        out = "polygon"

    img = load_asset_bgr(backend, key)
    provider = get_inference_provider(_provider_ctx(resolved))
    proposals = provider.segment_click(
        img,
        marks,
        output=out,
        cache_key=f"{asset_id}:{content_hash}",
    )
    items = _proposals_to_items(
        proposals, {}, force_class_id=active_class_id
    )
    db2 = SessionLocal()
    try:
        row = upsert_suggestion(
            db2,
            dataset_id=dataset_id,
            asset_id=asset_id,
            source="click",
            items=items,
            model_id=resolved.model_id,
            user_id=user_id,
        )
        logger.info(
            "assist_suggest_click dataset_id=%s asset_id=%s n=%s model_id=%s provider=%s",
            dataset_id,
            asset_id,
            len(items),
            resolved.model_id,
            resolved.provider,
        )
        return row
    finally:
        db2.close()


def accept_suggestions(
    db: Session,
    *,
    dataset_id: UUID,
    asset_id: UUID,
    user_id: str,
    indices: list[int] | None,
    class_overrides: dict[int, str] | None = None,
) -> Annotation:
    ds = db.get(Dataset, dataset_id)
    if ds is None:
        raise NotFoundError("数据集不存在")
    sug = db.scalar(
        select(AssistSuggestion).where(
            AssistSuggestion.dataset_id == dataset_id,
            AssistSuggestion.asset_id == asset_id,
        )
    )
    if sug is None or not sug.items:
        raise ValidationAppError("没有可接受的建议")
    items = list(sug.items)
    if indices is None:
        chosen = list(enumerate(items))
    else:
        chosen = [(i, items[i]) for i in indices if 0 <= i < len(items)]
    if not chosen:
        raise ValidationAppError("未选择任何建议")

    enabled = list(ds.enabled_annotation_types or ["rect"])
    allowed = class_id_set(db, dataset_id)
    # 建议可能在加类之前生成（classId 为空）；采纳时按当前词表再解析 labelHint
    name_to_id = build_name_to_class_id(_enabled_classes(db, dataset_id))
    overrides = class_overrides or {}
    new_shapes: list[dict[str, Any]] = []
    for i, it in chosen:
        cid = overrides.get(i) or it.get("classId")
        if not cid:
            hint = (it.get("labelHint") or "").strip()
            mapped, _ = map_detection_class(hint, name_to_id)
            if mapped is not None:
                cid = str(mapped)
        if not cid:
            hint = (it.get("labelHint") or "").strip() or "（未知）"
            raise ValidationAppError(
                f"建议 #{i} 类别「{hint}」不在本数据集词表中，请先创建该类或拒绝该建议"
            )
        if str(cid) not in allowed:
            hint = (it.get("labelHint") or "").strip()
            raise ValidationAppError(
                f"建议 #{i} 类别不属于本数据集"
                + (f"（{hint}）" if hint else "")
            )

        typ = it.get("type") or "rect"
        if typ not in enabled:
            if typ == "obb" and "rect" in enabled and it.get("bbox"):
                typ = "rect"
            elif "rect" in enabled and it.get("bbox"):
                typ = "rect"
            else:
                raise ValidationAppError(f"建议 #{i} 类型 {typ} 未启用")
        shape: dict[str, Any] = {"type": typ, "classId": str(cid)}
        if typ == "polygon":
            shape["points"] = it.get("points") or []
        elif typ == "obb":
            shape["cx"] = float(it["cx"])
            shape["cy"] = float(it["cy"])
            shape["w"] = float(it["w"])
            shape["h"] = float(it["h"])
            shape["angle"] = float(it.get("angle") or 0)
        elif typ == "classification":
            pass
        else:
            bbox = it.get("bbox")
            if (
                not isinstance(bbox, (list, tuple))
                or len(bbox) != 4
            ):
                raise ValidationAppError(
                    f"建议 #{i} 缺少有效 bbox（若使用分类权重，请确认已识别为 cls 模型）"
                )
            try:
                x1, y1, x2, y2 = (float(v) for v in bbox)
            except (TypeError, ValueError) as exc:
                raise ValidationAppError(f"建议 #{i} bbox 非法") from exc
            if x2 <= x1 or y2 <= y1:
                raise ValidationAppError(
                    f"建议 #{i} bbox 无效（x2>x1 且 y2>y1）；"
                    "分类模型被误当成检测时会出现此错误，请检查模型类型/文件名含 -cls"
                )
            shape["bbox"] = [x1, y1, x2, y2]
        new_shapes.append(shape)

    ann = db.scalar(
        select(Annotation).where(
            Annotation.dataset_id == dataset_id,
            Annotation.asset_id == asset_id,
        )
    )
    base = (
        dict(ann.shapes)
        if ann and isinstance(ann.shapes, dict)
        else {"format": "xyxy_abs", "items": []}
    )
    existing = list(base.get("items") or [])
    # 整图分类：接受后替换已有 classification；同次只保留一条（取所选中分数最高）
    cls_shapes = [s for s in new_shapes if s.get("type") == "classification"]
    other_shapes = [s for s in new_shapes if s.get("type") != "classification"]
    if cls_shapes:
        existing = [s for s in existing if s.get("type") != "classification"]
        best_i = None
        best_score = float("-inf")
        for i, it in chosen:
            if (it.get("type") or "") != "classification":
                continue
            try:
                sc = float(it.get("score") if it.get("score") is not None else -1)
            except (TypeError, ValueError):
                sc = -1.0
            if best_i is None or sc > best_score:
                best_i = i
                best_score = sc
        if best_i is not None:
            cid = overrides.get(best_i) or items[best_i].get("classId")
            cls_shapes = [{"type": "classification", "classId": str(cid)}]
        new_shapes = other_shapes + cls_shapes
    merged_items = existing + new_shapes
    shapes = get_registry().validate_shapes(
        {"format": "xyxy_abs", "items": merged_items},
        enabled_types=enabled,
        allowed_class_ids=allowed,
    )
    if ann is None:
        # 无草稿态：采纳后按数据集审核模式落到交审/就绪目标
        from app.auth.deps import get_membership
        from app.services.ann_status import complete_status_for_mode
        from app.services.assignment import is_project_owner

        m = get_membership(db, ds.project_id, user_id)
        owner = bool(m and is_project_owner(m))
        target = complete_status_for_mode(
            getattr(ds, "review_mode", None),
            as_owner=owner,
        )
        ann = Annotation(
            dataset_id=dataset_id,
            asset_id=asset_id,
            shapes=shapes,
            status=target,
            updated_by=user_id,
        )
        db.add(ann)
    else:
        ann.shapes = shapes
        ann.updated_by = user_id
        # 保留原状态（待审/就绪/驳回）；仅更新框

    # 移除已接受的建议项；若全接受则软删行
    if indices is None:
        mark_deleted(sug, user_id)
    else:
        remain = [it for j, it in enumerate(items) if j not in set(indices)]
        if not remain:
            mark_deleted(sug, user_id)
        else:
            sug.items = remain

    # 成员级「曾接受 AI」显式标记 + 模型快照（拒绝不清除）
    member = db.get(DatasetAsset, (dataset_id, asset_id))
    if member is not None:
        member.assist_accepted_at = datetime.now(timezone.utc)
        mid = (sug.model_id or "").strip()
        member.assist_last_model_id = mid or member.assist_last_model_id
        model_name: str | None = None
        if mid:
            from app.models.assist_model import AssistModel

            try:
                am = db.get(AssistModel, UUID(mid))
            except (ValueError, TypeError):
                am = None
            if am is not None:
                model_name = (am.display_name or am.slug or "").strip() or None
        if model_name:
            member.assist_last_model_name = model_name
        elif mid and not member.assist_last_model_name:
            member.assist_last_model_name = mid

    db.commit()
    db.refresh(ann)
    logger.info(
        "assist_accept dataset_id=%s asset_id=%s added=%s",
        dataset_id,
        asset_id,
        len(new_shapes),
    )
    return ann


def reject_suggestions(
    db: Session,
    *,
    dataset_id: UUID,
    asset_id: UUID,
    user_id: str,
    indices: list[int] | None,
) -> None:
    sug = db.scalar(
        select(AssistSuggestion).where(
            AssistSuggestion.dataset_id == dataset_id,
            AssistSuggestion.asset_id == asset_id,
        )
    )
    if sug is None:
        return
    if indices is None:
        mark_deleted(sug, user_id)
    else:
        items = list(sug.items or [])
        remain = [it for j, it in enumerate(items) if j not in set(indices)]
        if not remain:
            mark_deleted(sug, user_id)
        else:
            sug.items = remain
    db.commit()
    logger.info(
        "assist_reject dataset_id=%s asset_id=%s", dataset_id, asset_id
    )


def run_assist_batch(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    dataset_id = UUID(str(payload["dataset_id"]))
    user_id = str(payload.get("user_id") or "")
    conf = float(payload.get("conf") or 0.25)
    iou = float(payload.get("iou") or 0.45)
    model_id = payload.get("model_id")
    model_id_s = str(model_id) if model_id else None
    batch_prompt = payload.get("prompt")
    batch_prompt_s = (
        str(batch_prompt).strip() if batch_prompt is not None else None
    ) or None
    asset_ids = [UUID(str(x)) for x in (payload.get("asset_ids") or [])]
    total = len(asset_ids)
    done = 0
    failed = 0
    skipped = 0
    last_error: str | None = None
    # 同文案错误计数，便于「全挂同一原因」一眼看出
    error_counts: dict[str, int] = {}
    dataset_name = str(payload.get("dataset_name") or "").strip() or None
    if not dataset_name:
        db = SessionLocal()
        try:
            ds_row = db.get(Dataset, dataset_id)
            dataset_name = ds_row.name if ds_row is not None else None
        finally:
            db.close()

    # 手动恢复 / 同 job 续跑：跳过本 job 已写出建议的素材
    db = SessionLocal()
    try:
        already = _assist_batch_done_asset_ids(
            db, dataset_id=dataset_id, job_id=job_id
        )
    finally:
        db.close()
    skipped = len(already)
    done = skipped

    def _snapshot(*, phase: str = "running") -> dict[str, Any]:
        processed = done + failed
        # done 含 resume 跳过的已成功项；文案区分成功/失败，勿用「已完成」冒充成功
        if failed and done == 0:
            msg = f"失败 {failed}/{total}"
        elif failed:
            msg = f"成功 {done}/{total}（失败 {failed}）"
        else:
            msg = f"成功 {done}/{total}"
        if skipped and phase in ("running", "paused"):
            msg = f"{msg} · 已跳过 {skipped}"
        if last_error and failed:
            short = (
                last_error if len(last_error) <= 160 else last_error[:157] + "…"
            )
            msg = f"{msg} · {short}"
        if dataset_name:
            msg = f"「{dataset_name}」· {msg}"
        out: dict[str, Any] = {
            "phase": phase,
            "dataset_id": str(dataset_id),
            "dataset_name": dataset_name,
            "done": done,
            "failed": failed,
            "skipped": skipped,
            "processed": processed,
            "total": total,
            "message": msg,
        }
        if last_error:
            out["last_error"] = last_error[:2000]
        if error_counts:
            # 最多保留几种不同错误，避免 result 膨胀
            top = sorted(error_counts.items(), key=lambda x: -x[1])[:5]
            out["error_counts"] = [
                {"message": m, "count": c} for m, c in top
            ]
        return out

    _touch_assist_batch_job(
        job_id,
        progress=(done / total) if total else 0.0,
        result=_snapshot(),
    )

    for aid in asset_ids:
        if aid in already:
            continue
        db = SessionLocal()
        try:
            if job_cancel_requested(db, job_id):
                raise ConflictError("任务已取消")
            if job_pause_requested(db, job_id):
                raise JobPaused(_snapshot(phase="paused"))
        finally:
            db.close()
        try:
            run_suggest_image(
                dataset_id=dataset_id,
                asset_id=aid,
                user_id=user_id,
                conf=conf,
                iou=iou,
                model_id=model_id_s,
                prompt=batch_prompt_s,
            )
            # 标记 source=batch
            db = SessionLocal()
            try:
                row = db.scalar(
                    select(AssistSuggestion).where(
                        AssistSuggestion.dataset_id == dataset_id,
                        AssistSuggestion.asset_id == aid,
                    )
                )
                if row:
                    row.source = "batch"
                    row.job_id = job_id
                    db.commit()
            finally:
                db.close()
            done += 1
            already.add(aid)
        except ConflictError:
            raise
        except JobPaused:
            raise
        except Exception as exc:
            failed += 1
            err_text = str(exc).strip() or type(exc).__name__
            last_error = err_text
            key = err_text if len(err_text) <= 240 else err_text[:237] + "…"
            error_counts[key] = error_counts.get(key, 0) + 1
            logger.exception(
                "assist_batch_item_failed job_id=%s asset_id=%s err=%s",
                job_id,
                aid,
                err_text[:500],
            )
        processed = done + failed
        _touch_assist_batch_job(
            job_id,
            progress=(processed / total) if total else 1.0,
            result=_snapshot(),
        )
        # 本张结束后再查一次暂停（协作点）
        db = SessionLocal()
        try:
            if job_cancel_requested(db, job_id):
                raise ConflictError("任务已取消")
            if job_pause_requested(db, job_id):
                raise JobPaused(_snapshot(phase="paused"))
        finally:
            db.close()
    return _snapshot(phase="done")
