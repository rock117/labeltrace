"""YOLO 后处理：用假 ORT 输出验证 xyxy 框。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np

from app.assist.yolo_onnx import YoloOnnxDetector


def test_yolo_predict_from_fake_session(tmp_path: Path, monkeypatch) -> None:
    # 最小假权重文件仅占位；session 被 mock
    fake = tmp_path / "yolov8n.onnx"
    fake.write_bytes(b"onnx")
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()

    sess = MagicMock()
    inp = MagicMock()
    inp.name = "images"
    inp.shape = [1, 3, 640, 640]
    sess.get_inputs.return_value = [inp]
    # Ultralytics 导出常见 (1, 84, N)；N=1 时走 transpose → (1, 84)
    pred = np.zeros((1, 84, 2), dtype=np.float32)
    pred[0, 0, 1] = 320
    pred[0, 1, 1] = 320
    pred[0, 2, 1] = 100
    pred[0, 3, 1] = 100
    pred[0, 4, 1] = 0.95  # class 0
    sess.run.return_value = [pred]

    monkeypatch.setattr(
        "app.assist.yolo_onnx._ort_session", lambda _p: sess
    )
    det = YoloOnnxDetector(fake, model_id="yolov8n")
    img = np.zeros((640, 640, 3), dtype=np.uint8)
    boxes = det.predict(img, conf=0.25, iou=0.45)
    assert len(boxes) == 1
    assert boxes[0].class_name == "person"
    x1, y1, x2, y2 = boxes[0].xyxy
    assert x2 > x1 and y2 > y1
    get_settings.cache_clear()
