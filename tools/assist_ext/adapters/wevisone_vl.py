"""WeVisOne-VL → Assist HTTP JSON items（检测框；query 来自 prompt）。"""

from __future__ import annotations

from typing import Any

import numpy as np

from . import register


class WeVisOneVlAdapter:
    def __init__(
        self,
        *,
        model_path: str,
        device: str = "cuda:0",
        dtype: str = "bfloat16",
        backend: str = "transformers",
        task: str = "detection",
    ) -> None:
        from wevisone_vl import WeVisOneVL

        self._task = (task or "detection").strip() or "detection"
        self._model = WeVisOneVL(
            model_path,
            backend=backend,
            device=device,
            dtype=dtype,
        )

    def detect(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float,
        iou: float,
        prompt: str | None = None,
    ) -> list[dict[str, Any]]:
        del conf, iou  # WeVisOne 用生成式阈值；阈值可后续映射
        from PIL import Image

        query = (prompt or "").strip()
        if not query:
            raise ValueError("WeVisOne 需要 prompt/query（开放词汇）")
        rgb = image_bgr[:, :, ::-1]
        image = Image.fromarray(rgb.astype(np.uint8), mode="RGB")
        result = self._model.predict(
            image, task=self._task, query=query, temperature=0.0
        )
        boxes = getattr(result, "boxes", None) or []
        h, w = image_bgr.shape[:2]
        out: list[dict[str, Any]] = []
        for box in boxes:
            # 常见为归一化 xyxy 或像素 xyxy
            x1, y1, x2, y2 = [float(v) for v in box[:4]]
            if max(x1, y1, x2, y2) <= 1.5:
                x1, x2 = x1 * w, x2 * w
                y1, y2 = y1 * h, y2 * h
            out.append(
                {
                    "type": "rect",
                    "bbox": [x1, y1, x2, y2],
                    "score": None,
                    "labelHint": query,
                }
            )
        return out


def create(
    *,
    model_path: str,
    device: str = "cuda:0",
    dtype: str = "bfloat16",
    backend: str = "transformers",
    task: str = "detection",
    **_: Any,
) -> WeVisOneVlAdapter:
    return WeVisOneVlAdapter(
        model_path=model_path,
        device=device,
        dtype=dtype,
        backend=backend,
        task=task,
    )


register("wevisone_vl", create)
