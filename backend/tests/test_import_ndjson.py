"""Ultralytics NDJSON 解析与任务类型推断。"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from app.core.errors import ValidationAppError
from app.services.import_ndjson import parse_ndjson_bytes


def _sample_detect() -> bytes:
    header = {
        "type": "dataset",
        "task": "detect",
        "name": "Tiny",
        "class_names": {"0": "a", "1": "b"},
    }
    img = {
        "type": "image",
        "file": "x.jpg",
        "url": "https://example.com/x.jpg",
        "width": 100,
        "height": 80,
        "split": "train",
        "annotations": {"boxes": [[0, 0.5, 0.5, 0.2, 0.3]]},
    }
    return (json.dumps(header) + "\n" + json.dumps(img) + "\n").encode("utf-8")


def test_parse_detect_ndjson() -> None:
    pkg = parse_ndjson_bytes(_sample_detect())
    assert pkg.task == "detect"
    assert pkg.classes == ["a", "b"]
    assert len(pkg.images) == 1
    assert pkg.images[0].split == "train"
    assert "boxes" in pkg.images[0].annotations


def test_parse_rejects_missing_url() -> None:
    header = {
        "type": "dataset",
        "task": "detect",
        "class_names": {"0": "a"},
    }
    img = {
        "type": "image",
        "file": "x.jpg",
        "width": 10,
        "height": 10,
        "split": "val",
        "annotations": {"boxes": []},
    }
    raw = (json.dumps(header) + "\n" + json.dumps(img)).encode()
    with pytest.raises(ValidationAppError, match="url"):
        parse_ndjson_bytes(raw)


def test_parse_coco8_file_if_present() -> None:
    path = Path(r"C:\Users\zk187\Downloads\coco8.ndjson")
    if not path.is_file():
        pytest.skip("本机无 coco8.ndjson")
    pkg = parse_ndjson_bytes(path.read_bytes())
    assert pkg.task == "detect"
    assert pkg.name == "COCO8"
    assert len(pkg.classes) == 80
    assert len(pkg.images) == 8
    assert all(im.url.startswith("https://") for im in pkg.images)


def test_parse_segment_and_classify() -> None:
    seg_h = {
        "type": "dataset",
        "task": "segment",
        "class_names": {"0": "c"},
    }
    seg_i = {
        "type": "image",
        "file": "s.jpg",
        "url": "https://example.com/s.jpg",
        "width": 64,
        "height": 64,
        "split": "train",
        "annotations": {"segments": [[0, 0.1, 0.1, 0.9, 0.1, 0.9, 0.9]]},
    }
    pkg = parse_ndjson_bytes(
        (json.dumps(seg_h) + "\n" + json.dumps(seg_i)).encode()
    )
    assert pkg.task == "segment"

    clf_h = {
        "type": "dataset",
        "task": "classify",
        "class_names": {"0": "cat", "1": "dog"},
    }
    clf_i = {
        "type": "image",
        "file": "c.jpg",
        "url": "https://example.com/c.jpg",
        "width": 32,
        "height": 32,
        "split": "test",
        "annotations": {"classification": [1]},
    }
    pkg2 = parse_ndjson_bytes(
        (json.dumps(clf_h) + "\n" + json.dumps(clf_i)).encode()
    )
    assert pkg2.task == "classify"
