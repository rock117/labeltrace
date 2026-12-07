"""推测结果汇总：按类置信度 +（可选）相对工作区标注的 IoU 评测。"""

from __future__ import annotations

import csv
import io
from collections import defaultdict
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.annotation import Annotation
from app.models.ml_model import MlModel
from app.models.prediction_item import PredictionItem

_IOU_THRESH = 0.5


def _bbox(sh: dict[str, Any]) -> tuple[float, float, float, float] | None:
    raw = sh.get("bbox")
    if not isinstance(raw, (list, tuple)) or len(raw) < 4:
        return None
    try:
        x1, y1, x2, y2 = (float(raw[0]), float(raw[1]), float(raw[2]), float(raw[3]))
    except (TypeError, ValueError):
        return None
    if x2 <= x1 or y2 <= y1:
        return None
    return x1, y1, x2, y2


def _iou(
    a: tuple[float, float, float, float],
    b: tuple[float, float, float, float],
) -> float:
    ax1, ay1, ax2, ay2 = a
    bx1, by1, bx2, by2 = b
    ix1, iy1 = max(ax1, bx1), max(ay1, by1)
    ix2, iy2 = min(ax2, bx2), min(ay2, by2)
    iw, ih = max(0.0, ix2 - ix1), max(0.0, iy2 - iy1)
    inter = iw * ih
    if inter <= 0:
        return 0.0
    area_a = max(0.0, ax2 - ax1) * max(0.0, ay2 - ay1)
    area_b = max(0.0, bx2 - bx1) * max(0.0, by2 - by1)
    union = area_a + area_b - inter
    return inter / union if union > 0 else 0.0


def _class_key(sh: dict[str, Any], id_to_name: dict[str, str]) -> str:
    cid = str(sh.get("classId") or "")
    cname = str(sh.get("className") or "")
    if cid and cid in id_to_name:
        return id_to_name[cid]
    if cname:
        return cname
    if cid:
        return cid
    return "object"


def _gt_rects(shapes: Any, id_to_name: dict[str, str]) -> list[tuple[str, tuple[float, float, float, float]]]:
    items: list[Any]
    if isinstance(shapes, dict):
        raw = shapes.get("items")
        items = raw if isinstance(raw, list) else []
    elif isinstance(shapes, list):
        items = shapes
    else:
        items = []
    out: list[tuple[str, tuple[float, float, float, float]]] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        if str(it.get("type") or "rect") != "rect":
            continue
        box = _bbox(it)
        if box is None:
            continue
        out.append((_class_key(it, id_to_name), box))
    return out


def _pred_rects(
    shapes: Any, id_to_name: dict[str, str]
) -> list[tuple[str, tuple[float, float, float, float], float | None]]:
    if not isinstance(shapes, list):
        return []
    out: list[tuple[str, tuple[float, float, float, float], float | None]] = []
    for it in shapes:
        if not isinstance(it, dict):
            continue
        box = _bbox(it)
        if box is None:
            continue
        sc = it.get("score")
        score = float(sc) if isinstance(sc, (int, float)) else None
        out.append((_class_key(it, id_to_name), box, score))
    return out


def _match(
    preds: list[tuple[str, tuple[float, float, float, float], float | None]],
    gts: list[tuple[str, tuple[float, float, float, float]]],
    *,
    thresh: float,
) -> tuple[dict[str, int], dict[str, int], dict[str, int]]:
    """返回每类 tp / fp / fn。同类贪心按 IoU。"""
    tp: dict[str, int] = defaultdict(int)
    fp: dict[str, int] = defaultdict(int)
    fn: dict[str, int] = defaultdict(int)
    used: set[int] = set()
    for pname, pbox, _sc in preds:
        best_i = -1
        best_iou = thresh
        for i, (gname, gbox) in enumerate(gts):
            if i in used or gname != pname:
                continue
            v = _iou(pbox, gbox)
            if v >= best_iou:
                best_iou = v
                best_i = i
        if best_i >= 0:
            used.add(best_i)
            tp[pname] += 1
        else:
            fp[pname] += 1
    for i, (gname, _gbox) in enumerate(gts):
        if i not in used:
            fn[gname] += 1
    return tp, fp, fn


def _prf(tp: int, fp: int, fn: int) -> tuple[float | None, float | None, float | None]:
    prec = tp / (tp + fp) if (tp + fp) else None
    rec = tp / (tp + fn) if (tp + fn) else None
    if prec is None or rec is None or (prec + rec) == 0:
        f1 = None
    else:
        f1 = 2 * prec * rec / (prec + rec)
    return prec, rec, f1


def build_infer_summary(
    db: Session,
    *,
    items: list[PredictionItem],
    processed: int,
    skipped: int,
    input_kind: str,
    input_ref: dict[str, Any],
    model: MlModel | None,
) -> dict[str, Any]:
    id_to_name: dict[str, str] = {}
    if model and isinstance(model.classes, list):
        for c in model.classes:
            if isinstance(c, dict) and c.get("id") and c.get("name") is not None:
                id_to_name[str(c["id"])] = str(c["name"])

    per: dict[str, dict[str, Any]] = {}
    box_total = 0
    images_with_boxes = 0
    all_scores: list[float] = []

    def bucket(name: str) -> dict[str, Any]:
        if name not in per:
            per[name] = {
                "name": name,
                "count": 0,
                "images": 0,
                "scores": [],
            }
        return per[name]

    pred_by_asset: dict[UUID, list[tuple[str, tuple[float, float, float, float], float | None]]] = {}

    for p in items:
        rects = _pred_rects(p.shapes, id_to_name)
        pred_by_asset[p.asset_id] = rects
        seen: set[str] = set()
        if rects:
            images_with_boxes += 1
        for name, _box, score in rects:
            b = bucket(name)
            b["count"] += 1
            box_total += 1
            seen.add(name)
            if score is not None:
                b["scores"].append(score)
                all_scores.append(score)
        for name in seen:
            bucket(name)["images"] += 1

    eval_ok = False
    tp_all = fp_all = fn_all = 0
    images_with_gt = 0
    class_eval: dict[str, dict[str, int]] = defaultdict(
        lambda: {"tp": 0, "fp": 0, "fn": 0}
    )

    if input_kind == "dataset":
        did = input_ref.get("dataset_id") or input_ref.get("datasetId")
        if did and pred_by_asset:
            dataset_id = UUID(str(did))
            anns = list(
                db.scalars(
                    select(Annotation).where(
                        Annotation.dataset_id == dataset_id,
                        Annotation.asset_id.in_(list(pred_by_asset.keys())),
                    )
                ).all()
            )
            gt_map = {a.asset_id: _gt_rects(a.shapes, id_to_name) for a in anns}
            if any(gt_map.values()):
                eval_ok = True
                for aid, preds in pred_by_asset.items():
                    gts = gt_map.get(aid) or []
                    if gts:
                        images_with_gt += 1
                    tp, fp, fn = _match(preds, gts, thresh=_IOU_THRESH)
                    names = set(tp) | set(fp) | set(fn)
                    for n in names:
                        class_eval[n]["tp"] += tp.get(n, 0)
                        class_eval[n]["fp"] += fp.get(n, 0)
                        class_eval[n]["fn"] += fn.get(n, 0)
                        tp_all += tp.get(n, 0)
                        fp_all += fp.get(n, 0)
                        fn_all += fn.get(n, 0)

    by_class: list[dict[str, Any]] = []
    names = set(per) | set(class_eval)
    for name in names:
        b = per.get(name) or {"name": name, "count": 0, "images": 0, "scores": []}
        scores: list[float] = list(b["scores"])
        row: dict[str, Any] = {
            "name": name,
            "count": int(b["count"]),
            "images": int(b["images"]),
            "avgScore": round(sum(scores) / len(scores), 4) if scores else None,
            "minScore": round(min(scores), 4) if scores else None,
            "maxScore": round(max(scores), 4) if scores else None,
        }
        if eval_ok:
            ev = class_eval.get(name) or {"tp": 0, "fp": 0, "fn": 0}
            prec, rec, f1 = _prf(ev["tp"], ev["fp"], ev["fn"])
            row.update(
                {
                    "tp": ev["tp"],
                    "fp": ev["fp"],
                    "fn": ev["fn"],
                    "precision": round(prec, 4) if prec is not None else None,
                    "recall": round(rec, 4) if rec is not None else None,
                    "f1": round(f1, 4) if f1 is not None else None,
                }
            )
        by_class.append(row)
    by_class.sort(key=lambda r: (-int(r["count"]), str(r["name"])))

    out: dict[str, Any] = {
        "processed": processed,
        "skipped": skipped,
        "boxCount": box_total,
        "imagesWithBoxes": images_with_boxes,
        "emptyImages": max(processed - images_with_boxes, 0),
        "avgScore": round(sum(all_scores) / len(all_scores), 4) if all_scores else None,
        "byClass": by_class,
        "eval": None,
    }
    if eval_ok:
        prec, rec, f1 = _prf(tp_all, fp_all, fn_all)
        out["eval"] = {
            "source": "dataset_workspace",
            "iou": _IOU_THRESH,
            "imagesWithGt": images_with_gt,
            "tp": tp_all,
            "fp": fp_all,
            "fn": fn_all,
            "precision": round(prec, 4) if prec is not None else None,
            "recall": round(rec, 4) if rec is not None else None,
            "f1": round(f1, 4) if f1 is not None else None,
        }
    return out


def _cell(v: Any) -> str:
    if v is None:
        return ""
    if isinstance(v, float):
        return f"{v:.4f}".rstrip("0").rstrip(".")
    return str(v)


def render_infer_csv(
    summary: dict[str, Any],
    details: list[tuple[str, str, list[Any]]],
) -> bytes:
    """UTF-8 BOM CSV：总体、按类、逐框。Excel 可直接打开。"""
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(["总体"])
    w.writerow(["处理", "跳过", "检测框", "有框图", "空图", "均置信度", "精确率", "召回率", "F1"])
    ev = summary.get("eval") if isinstance(summary.get("eval"), dict) else {}
    w.writerow(
        [
            _cell(summary.get("processed")),
            _cell(summary.get("skipped")),
            _cell(summary.get("boxCount")),
            _cell(summary.get("imagesWithBoxes")),
            _cell(summary.get("emptyImages")),
            _cell(summary.get("avgScore")),
            _cell(ev.get("precision")),
            _cell(ev.get("recall")),
            _cell(ev.get("f1")),
        ]
    )
    w.writerow([])
    w.writerow(["按类别"])
    w.writerow(
        [
            "类别",
            "检测框",
            "出现图",
            "均置信度",
            "最低",
            "最高",
            "精确率",
            "召回率",
            "F1",
            "TP",
            "FP",
            "FN",
        ]
    )
    for row in summary.get("byClass") or []:
        if not isinstance(row, dict):
            continue
        w.writerow(
            [
                row.get("name") or "",
                _cell(row.get("count")),
                _cell(row.get("images")),
                _cell(row.get("avgScore")),
                _cell(row.get("minScore")),
                _cell(row.get("maxScore")),
                _cell(row.get("precision")),
                _cell(row.get("recall")),
                _cell(row.get("f1")),
                _cell(row.get("tp")),
                _cell(row.get("fp")),
                _cell(row.get("fn")),
            ]
        )
    w.writerow([])
    w.writerow(["检测明细"])
    w.writerow(["素材ID", "文件名", "类别", "置信度", "x1", "y1", "x2", "y2"])
    for asset_id, filename, shapes in details:
        if not isinstance(shapes, list):
            continue
        for sh in shapes:
            if not isinstance(sh, dict):
                continue
            box = sh.get("bbox")
            if not isinstance(box, (list, tuple)) or len(box) < 4:
                continue
            w.writerow(
                [
                    asset_id,
                    filename,
                    sh.get("className") or sh.get("classId") or "",
                    _cell(sh.get("score")),
                    _cell(box[0]),
                    _cell(box[1]),
                    _cell(box[2]),
                    _cell(box[3]),
                ]
            )
    return buf.getvalue().encode("utf-8-sig")
