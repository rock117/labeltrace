"""Mock 推测：为 image/frame 生成假检测框。"""

from __future__ import annotations

import hashlib
from typing import Any
from uuid import UUID

from app.ml.base import (
    InferAssetPrediction,
    InferContext,
    InferProvider,
    InferResult,
)


def _class_for(classes: list[dict[str, Any]], idx: int) -> tuple[str, str]:
    if classes:
        c = classes[idx % len(classes)]
        return str(c.get("id") or "mock"), str(c.get("name") or "object")
    return "mock-class", "object"


class MockInferProvider(InferProvider):
    provider_id = "mock"
    executor_id = "mock"  # 历史别名

    def run(self, ctx: InferContext, assets: list[dict[str, Any]]) -> InferResult:
        preds: list[InferAssetPrediction] = []
        processed = 0
        skipped = 0
        for raw in assets:
            kind = str(raw.get("media_kind") or "")
            if kind not in ("image", "frame"):
                skipped += 1
                continue
            aid = raw["id"]
            if not isinstance(aid, UUID):
                aid = UUID(str(aid))
            w = int(raw.get("width") or 640)
            h = int(raw.get("height") or 480)
            hsh = hashlib.md5(f"{ctx.run_id}:{aid}".encode()).hexdigest()
            n = 1 + (int(hsh[:2], 16) % 3)
            shapes: list[dict[str, Any]] = []
            for i in range(n):
                cid, cname = _class_for(ctx.classes, i)
                # 假框：落在图内中部附近
                ox = (int(hsh[2 + i : 4 + i], 16) % max(w // 4, 1)) + w // 8
                oy = (int(hsh[4 + i : 6 + i], 16) % max(h // 4, 1)) + h // 8
                bw = max(w // 8, 20)
                bh = max(h // 8, 20)
                x1 = min(ox, w - 2)
                y1 = min(oy, h - 2)
                x2 = min(x1 + bw, w - 1)
                y2 = min(y1 + bh, h - 1)
                score = 0.55 + (int(hsh[6 + i], 16) % 40) / 100.0
                shapes.append(
                    {
                        "type": "rect",
                        "format": "xyxy_abs",
                        "bbox": [float(x1), float(y1), float(x2), float(y2)],
                        "classId": cid,
                        "className": cname,
                        "score": round(score, 3),
                    }
                )
            preds.append(InferAssetPrediction(asset_id=aid, shapes=shapes))
            processed += 1
        return InferResult(predictions=preds, processed=processed, skipped=skipped)


MockInferExecutor = MockInferProvider
