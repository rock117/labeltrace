"""YOLO-obb / YOLO-cls 假 ORT 输出。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock
from uuid import uuid4

import numpy as np
import pytest

from app.assist.yolo_cls_onnx import YoloClsOnnxDetector
from app.assist.yolo_obb_onnx import YoloObbOnnxDetector
from app.services.assist import _cls_to_items, _obb_to_items


def test_yolo_obb_decode(tmp_path: Path, monkeypatch) -> None:
    fake = tmp_path / "obb.onnx"
    fake.write_bytes(b"onnx")
    sess = MagicMock()
    inp = MagicMock()
    inp.name = "images"
    inp.shape = [1, 3, 640, 640]
    sess.get_inputs.return_value = [inp]
    # 4 + 15 + 1 = 20 channels (DOTA)
    pred = np.zeros((20, 2), dtype=np.float32)
    pred[0, 1] = 320
    pred[1, 1] = 320
    pred[2, 1] = 80
    pred[3, 1] = 40
    pred[4, 1] = 0.9  # class 0
    pred[19, 1] = 0.3  # angle rad
    sess.run.return_value = [pred]
    monkeypatch.setattr("app.assist.yolo_obb_onnx._ort_session", lambda _p: sess)
    monkeypatch.setattr(
        "app.assist.yolo_obb_onnx._rotated_nms",
        lambda boxes, scores, iou: list(range(len(scores))),
    )
    det = YoloObbOnnxDetector(fake, model_id="obb", xal_type="yolov8_obb")
    img = np.zeros((640, 640, 3), dtype=np.uint8)
    boxes = det.predict_obb(img, conf=0.25, iou=0.5)
    assert len(boxes) == 1
    assert boxes[0].class_index == 0
    assert boxes[0].w == pytest.approx(80, rel=0.05)
    assert abs(boxes[0].angle_deg - np.degrees(0.3)) < 1e-3


def test_yolo_cls_decode(tmp_path: Path, monkeypatch) -> None:
    fake = tmp_path / "cls.onnx"
    fake.write_bytes(b"onnx")
    sess = MagicMock()
    inp = MagicMock()
    inp.name = "images"
    inp.shape = [1, 3, 224, 224]
    sess.get_inputs.return_value = [inp]
    logits = np.array([[1.0, 3.0, 0.2]], dtype=np.float32)
    sess.run.return_value = [logits]
    monkeypatch.setattr("app.assist.yolo_cls_onnx._ort_session", lambda _p: sess)
    det = YoloClsOnnxDetector(
        fake,
        model_id="cls",
        xal_type="yolov8_cls",
        class_names=["a", "b", "c"],
    )
    img = np.zeros((224, 224, 3), dtype=np.uint8)
    preds = det.predict_cls(img, top_k=2)
    assert len(preds) >= 1
    assert preds[0].class_name == "b"
    assert preds[0].score > 0.5


def test_yolo_cls_imagenet_fallback(tmp_path: Path, monkeypatch) -> None:
    from app.assist.imagenet1000 import IMAGENET1000
    from app.assist.yolo_cls_onnx import resolve_cls_class_names

    assert resolve_cls_class_names([], 1000)[949] == "strawberry"
    assert resolve_cls_class_names([], 1000)[47] == "African chameleon"
    assert resolve_cls_class_names([f"class_{i}" for i in range(1000)], 1000)[
        949
    ] == "strawberry"
    assert resolve_cls_class_names(["a"], 3) == ["class_0", "class_1", "class_2"]
    assert resolve_cls_class_names(["a", "b", "c"], 3) == ["a", "b", "c"]

    fake = tmp_path / "cls1000.onnx"
    fake.write_bytes(b"onnx")
    sess = MagicMock()
    inp = MagicMock()
    inp.name = "images"
    inp.shape = [1, 3, 224, 224]
    sess.get_inputs.return_value = [inp]
    meta = MagicMock()
    meta.custom_metadata_map = {}
    sess.get_modelmeta.return_value = meta
    logits = np.zeros((1, 1000), dtype=np.float32)
    logits[0, 949] = 8.0
    sess.run.return_value = [logits]
    monkeypatch.setattr("app.assist.yolo_cls_onnx._ort_session", lambda _p: sess)
    det = YoloClsOnnxDetector(fake, model_id="cls", xal_type="yolo11_cls")
    img = np.zeros((224, 224, 3), dtype=np.uint8)
    preds = det.predict_cls(img, top_k=1)
    assert preds[0].class_name == IMAGENET1000[949]
    assert preds[0].class_index == 949
    assert preds[0].score > 0.5


def test_obb_cls_item_helpers() -> None:
    from app.assist.yolo_obb_onnx import ObbBox
    from app.assist.yolo_cls_onnx import ClsPred

    cid = uuid4()
    name_to_id = {"plane": cid}
    items = _obb_to_items(
        [
            ObbBox(
                cx=10,
                cy=20,
                w=30,
                h=40,
                angle_deg=15,
                score=0.8,
                class_name="plane",
                class_index=0,
            )
        ],
        name_to_id,
        prefer_obb=True,
    )
    assert items[0]["type"] == "obb"
    assert items[0]["angle"] == 15
    assert items[0]["classId"] == str(cid)

    cls_items = _cls_to_items(
        [ClsPred(class_name="plane", class_index=0, score=0.7)],
        name_to_id,
    )
    assert cls_items[0]["type"] == "classification"
