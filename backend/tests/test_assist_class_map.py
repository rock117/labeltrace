"""类别映射与缺权重错误形态。"""

from uuid import uuid4

import pytest

from app.assist.class_map import build_name_to_class_id, map_detection_class
from app.assist.weights import resolve_weight
from app.core.errors import ValidationAppError


def test_map_detection_class_case_insensitive() -> None:
    cid = uuid4()
    m = build_name_to_class_id([{"id": cid, "name": "Person"}])
    got, hint = map_detection_class("person", m)
    assert got == cid
    assert hint == "person"
    miss, hint2 = map_detection_class("alien", m)
    assert miss is None
    assert hint2 == "alien"


def test_resolve_weight_missing_raises(tmp_path, monkeypatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    with pytest.raises(ValidationAppError):
        resolve_weight("no-such.onnx", url=None)
    get_settings.cache_clear()
