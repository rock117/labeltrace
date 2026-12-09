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
from app.assist.detector import get_assist_detector
from app.assist.segmentor import get_assist_segmentor
from app.annotation.registry import get_registry
from app.core.errors import NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.db.soft_delete import mark_deleted
from app.models.annotation import Annotation
from app.models.asset import Asset
from app.models.assist_suggestion import AssistSuggestion
from app.models.dataset import Dataset
from app.models.dataset_asset import DatasetAsset
from app.services.assist_catalog import resolve_assist_weight
from app.services.project_classes import class_id_set, list_classes
from app.storage.factory import get_blob_store

logger = get_logger("labeltrace.assist")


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


def _boxes_to_items(
    boxes: list[Any],
    name_to_id: dict[str, UUID],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for b in boxes:
        cid, hint = map_detection_class(b.class_name, name_to_id)
        items.append(
            {
                "type": "rect",
                "bbox": [b.xyxy[0], b.xyxy[1], b.xyxy[2], b.xyxy[3]],
                "score": b.score,
                "labelHint": hint,
                "classId": str(cid) if cid else None,
            }
        )
    return items


def _seg_instances_to_items(
    instances: list[Any],
    name_to_id: dict[str, UUID],
    *,
    prefer_polygon: bool,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for inst in instances:
        b = inst.box
        cid, hint = map_detection_class(b.class_name, name_to_id)
        if prefer_polygon and getattr(inst, "polygon", None):
            items.append(
                {
                    "type": "polygon",
                    "points": inst.polygon,
                    "score": b.score,
                    "labelHint": hint,
                    "classId": str(cid) if cid else None,
                }
            )
        else:
            items.append(
                {
                    "type": "rect",
                    "bbox": [b.xyxy[0], b.xyxy[1], b.xyxy[2], b.xyxy[3]],
                    "score": b.score,
                    "labelHint": hint,
                    "classId": str(cid) if cid else None,
                }
            )
    return items


def _obb_to_items(
    boxes: list[Any],
    name_to_id: dict[str, UUID],
    *,
    prefer_obb: bool,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for b in boxes:
        cid, hint = map_detection_class(b.class_name, name_to_id)
        if prefer_obb:
            items.append(
                {
                    "type": "obb",
                    "cx": b.cx,
                    "cy": b.cy,
                    "w": b.w,
                    "h": b.h,
                    "angle": b.angle_deg,
                    "score": b.score,
                    "labelHint": hint,
                    "classId": str(cid) if cid else None,
                }
            )
        else:
            # 未启用 obb：回退轴对齐外接框
            hw, hh = b.w / 2.0, b.h / 2.0
            items.append(
                {
                    "type": "rect",
                    "bbox": [b.cx - hw, b.cy - hh, b.cx + hw, b.cy + hh],
                    "score": b.score,
                    "labelHint": hint,
                    "classId": str(cid) if cid else None,
                }
            )
    return items


def _cls_to_items(
    preds: list[Any],
    name_to_id: dict[str, UUID],
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for p in preds:
        cid, hint = map_detection_class(p.class_name, name_to_id)
        items.append(
            {
                "type": "classification",
                "score": p.score,
                "labelHint": hint,
                "classId": str(cid) if cid else None,
            }
        )
    return items


def _segments_to_items(
    segs: list[Any],
    *,
    class_id: str | None,
) -> list[dict[str, Any]]:
    items: list[dict[str, Any]] = []
    for s in segs:
        row: dict[str, Any] = {
            "type": s.kind,
            "score": s.score,
            "labelHint": "",
            "classId": class_id,
        }
        if s.kind == "polygon" and s.points:
            row["points"] = s.points
        else:
            row["type"] = "rect"
            row["bbox"] = s.bbox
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


def run_suggest_image(
    *,
    dataset_id: UUID,
    asset_id: UUID,
    user_id: str,
    conf: float,
    iou: float,
    model_id: str | None = None,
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
        enabled_types = list(ds.enabled_annotation_types or ["rect"])
        backend = asset.storage_backend
        key = asset.storage_key
        db.close()
    except Exception:
        db.close()
        raise

    detector = get_assist_detector(
        weight_path=resolved.detect_path,
        model_id=resolved.model_id,
        xal_type=resolved.xal_type,
    )
    img = load_asset_bgr(backend, key)
    from app.assist.yolo_cls_onnx import YoloClsOnnxDetector
    from app.assist.yolo_obb_onnx import YoloObbOnnxDetector
    from app.assist.yolo_pt import YoloPtDetector
    from app.assist.yolo_seg_onnx import YoloSegOnnxDetector

    prefer_polygon = "polygon" in enabled_types
    prefer_obb = "obb" in enabled_types
    if isinstance(detector, YoloSegOnnxDetector) or (
        isinstance(detector, YoloPtDetector)
        and detector.task_hint == "yolo_pt_seg"
    ):
        instances = detector.predict_instances(
            img, conf=conf, iou=iou, want_polygon=prefer_polygon
        )
        items = _seg_instances_to_items(
            instances, name_to_id, prefer_polygon=prefer_polygon
        )
    elif isinstance(detector, YoloObbOnnxDetector) or (
        isinstance(detector, YoloPtDetector)
        and detector.task_hint == "yolo_pt_obb"
    ):
        if not prefer_obb and "rect" not in enabled_types:
            raise ValidationAppError(
                "YOLO-obb 建议需要数据集启用 obb（或 rect 以回退轴对齐框）"
            )
        obb_boxes = detector.predict_obb(img, conf=conf, iou=iou)
        items = _obb_to_items(obb_boxes, name_to_id, prefer_obb=prefer_obb)
    elif isinstance(detector, YoloClsOnnxDetector) or (
        isinstance(detector, YoloPtDetector)
        and detector.task_hint == "yolo_pt_cls"
    ):
        if "classification" not in enabled_types:
            raise ValidationAppError(
                "分类模型建议需要数据集启用 classification 标注类型"
            )
        preds = detector.predict_cls(img, conf=0.0, top_k=5)
        items = _cls_to_items(preds, name_to_id)
    else:
        boxes = detector.predict(img, conf=conf, iou=iou)
        items = _boxes_to_items(boxes, name_to_id)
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
            "assist_suggest_image dataset_id=%s asset_id=%s n=%s model_id=%s",
            dataset_id,
            asset_id,
            len(items),
            resolved.model_id,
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

    seg = get_assist_segmentor(
        encoder_path=resolved.encoder_path,
        decoder_path=resolved.decoder_path,
        model_id=resolved.model_id,
        xal_type=resolved.xal_type,
    )

    out = "polygon" if output == "polygon" and "polygon" in enabled else "rect"
    if out == "polygon" and "polygon" not in enabled:
        out = "rect"
    if out == "rect" and "rect" not in enabled and "polygon" in enabled:
        out = "polygon"

    img = load_asset_bgr(backend, key)
    results = seg.predict(
        img,
        marks,
        output=out,
        cache_key=f"{asset_id}:{content_hash}",
    )
    items = _segments_to_items(results, class_id=active_class_id)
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
            "assist_suggest_click dataset_id=%s asset_id=%s n=%s model_id=%s",
            dataset_id,
            asset_id,
            len(items),
            resolved.model_id,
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
        ann = Annotation(
            dataset_id=dataset_id,
            asset_id=asset_id,
            shapes=shapes,
            status="draft",
            updated_by=user_id,
        )
        db.add(ann)
    else:
        ann.shapes = shapes
        ann.updated_by = user_id
        # 采纳即进入编辑态；已就绪/待审须降为 draft，与人工改框一致
        ann.status = "draft"

    # 移除已接受的建议项；若全接受则软删行
    if indices is None:
        mark_deleted(sug, user_id)
    else:
        remain = [it for j, it in enumerate(items) if j not in set(indices)]
        if not remain:
            mark_deleted(sug, user_id)
        else:
            sug.items = remain

    # 成员级「曾接受 AI」显式标记（拒绝不清除）
    member = db.get(DatasetAsset, (dataset_id, asset_id))
    if member is not None:
        member.assist_accepted_at = datetime.now(timezone.utc)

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
    asset_ids = [UUID(str(x)) for x in (payload.get("asset_ids") or [])]
    done = 0
    failed = 0
    for aid in asset_ids:
        try:
            run_suggest_image(
                dataset_id=dataset_id,
                asset_id=aid,
                user_id=user_id,
                conf=conf,
                iou=iou,
                model_id=model_id_s,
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
        except Exception:
            failed += 1
            logger.exception(
                "assist_batch_item_failed job_id=%s asset_id=%s", job_id, aid
            )
    return {"done": done, "failed": failed, "total": len(asset_ids)}
