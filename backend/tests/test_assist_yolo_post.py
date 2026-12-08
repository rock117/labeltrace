"""YOLO 后处理：假 ORT 输出覆盖 v8 / v5 / v10 布局。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.assist.yolo_onnx import YoloOnnxDetector, detect_layout, decode_predictions
from app.assist.coco80 import COCO80
from app.core.errors import ValidationAppError


def _det(tmp_path: Path, monkeypatch, *, pred, xal_type: str | None = None):
    fake = tmp_path / "model.onnx"
    fake.write_bytes(b"onnx")
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()

    sess = MagicMock()
    inp = MagicMock()
    inp.name = "images"
    inp.shape = [1, 3, 640, 640]
    sess.get_inputs.return_value = [inp]
    sess.run.return_value = [pred]
    monkeypatch.setattr("app.assist.yolo_onnx._ort_session", lambda _p: sess)
    return YoloOnnxDetector(fake, model_id="test", xal_type=xal_type)


def test_yolo_v8_layout(tmp_path: Path, monkeypatch) -> None:
    pred = np.zeros((1, 84, 2), dtype=np.float32)
    pred[0, 0, 1] = 320
    pred[0, 1, 1] = 320
    pred[0, 2, 1] = 100
    pred[0, 3, 1] = 100
    pred[0, 4, 1] = 0.95
    det = _det(tmp_path, monkeypatch, pred=pred, xal_type="yolov8")
    img = np.zeros((640, 640, 3), dtype=np.uint8)
    boxes = det.predict(img, conf=0.25, iou=0.45)
    assert len(boxes) == 1
    assert boxes[0].class_name == "person"
    x1, y1, x2, y2 = boxes[0].xyxy
    assert x2 > x1 and y2 > y1
    from app.core.config import get_settings

    get_settings.cache_clear()


def test_yolo_v5_objectness_layout(tmp_path: Path, monkeypatch) -> None:
    # (1, N, 85): xywh + obj + 80 cls
    pred = np.zeros((1, 2, 85), dtype=np.float32)
    pred[0, 1, 0] = 320
    pred[0, 1, 1] = 320
    pred[0, 1, 2] = 80
    pred[0, 1, 3] = 80
    pred[0, 1, 4] = 0.9  # objectness
    pred[0, 1, 5] = 0.95  # class 0
    det = _det(tmp_path, monkeypatch, pred=pred, xal_type="yolov5")
    img = np.zeros((640, 640, 3), dtype=np.uint8)
    boxes = det.predict(img, conf=0.25, iou=0.45)
    assert len(boxes) == 1
    assert boxes[0].class_index == 0
    assert boxes[0].score == pytest.approx(0.9 * 0.95, rel=1e-3)
    from app.core.config import get_settings

    get_settings.cache_clear()


def test_yolo_v10_end2end_layout(tmp_path: Path, monkeypatch) -> None:
    # (1, N, 6): xyxy + score + class
    pred = np.zeros((1, 2, 6), dtype=np.float32)
    pred[0, 0, :] = [10, 20, 110, 120, 0.05, 3]  # below conf
    pred[0, 1, :] = [100, 100, 200, 220, 0.88, 2]
    det = _det(tmp_path, monkeypatch, pred=pred, xal_type="yolov10")
    img = np.zeros((640, 640, 3), dtype=np.uint8)
    boxes = det.predict(img, conf=0.25, iou=0.45)
    assert len(boxes) == 1
    assert boxes[0].class_index == 2
    assert boxes[0].score == pytest.approx(0.88)
    from app.core.config import get_settings

    get_settings.cache_clear()


def test_detect_layout_hints() -> None:
    assert detect_layout(np.zeros((84, 10)), xal_type="yolov8") == "v8"
    assert detect_layout(np.zeros((10, 85)), xal_type="yolov5") == "v5"
    assert detect_layout(np.zeros((300, 6)), xal_type="yolov10") == "v10"


def test_unknown_layout_raises() -> None:
    with pytest.raises(ValidationAppError, match="无法识别"):
        decode_predictions(
            np.zeros((3, 3), dtype=np.float32),
            conf=0.25,
            iou=0.45,
            xal_type=None,
            class_names=list(COCO80),
            letterbox_meta=(1.0, 0.0, 0.0),
            img_hw=(640, 640),
        )
