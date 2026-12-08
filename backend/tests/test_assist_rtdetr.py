"""RT-DETR 后处理：假 ORT 输出。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.assist.rtdetr_onnx import RtDetrOnnxDetector


def test_rtdetr_predict(tmp_path: Path, monkeypatch) -> None:
    fake = tmp_path / "rtdetr.onnx"
    fake.write_bytes(b"onnx")
    sess = MagicMock()
    inp = MagicMock()
    inp.name = "images"
    inp.shape = [1, 3, 640, 640]
    sess.get_inputs.return_value = [inp]
    # (N, 4+80) cxywh + class scores in (0,1)
    det = np.zeros((2, 84), dtype=np.float32)
    det[0, :4] = [0.5, 0.5, 0.2, 0.2]
    det[0, 4] = 0.91
    det[1, :4] = [0.2, 0.2, 0.1, 0.1]
    det[1, 5] = 0.1  # below conf
    sess.run.return_value = [det]
    monkeypatch.setattr("app.assist.rtdetr_onnx._ort_session", lambda _p: sess)
    det_model = RtDetrOnnxDetector(fake, model_id="rt", xal_type="rtdetr")
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    boxes = det_model.predict(img, conf=0.25)
    assert len(boxes) == 1
    assert boxes[0].class_index == 0
    assert boxes[0].score == pytest.approx(0.91)
    x1, y1, x2, y2 = boxes[0].xyxy
    assert x2 > x1 and y2 > y1
