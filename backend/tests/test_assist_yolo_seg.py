"""YOLO-seg：假 ORT 输出 → 框实例。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.assist.yolo_seg_onnx import YoloSegOnnxDetector


def test_yolo_seg_boxes(tmp_path: Path, monkeypatch) -> None:
    fake = tmp_path / "yolov8n-seg.onnx"
    fake.write_bytes(b"onnx")
    sess = MagicMock()
    inp = MagicMock()
    inp.name = "images"
    inp.shape = [1, 3, 640, 640]
    sess.get_inputs.return_value = [inp]
    # (116, N): 4 + 80 + 32
    pred = np.zeros((116, 2), dtype=np.float32)
    pred[0, 1] = 320
    pred[1, 1] = 320
    pred[2, 1] = 100
    pred[3, 1] = 100
    pred[4, 1] = 0.92
    sess.run.return_value = [pred]
    monkeypatch.setattr("app.assist.yolo_seg_onnx._ort_session", lambda _p: sess)
    det = YoloSegOnnxDetector(fake, model_id="seg", xal_type="yolov8_seg")
    img = np.zeros((640, 640, 3), dtype=np.uint8)
    inst = det.predict_instances(img, conf=0.25, want_polygon=False)
    assert len(inst) == 1
    assert inst[0].box.class_index == 0
    assert inst[0].box.score == pytest.approx(0.92)
    assert inst[0].polygon is None
