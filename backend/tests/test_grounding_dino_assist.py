"""GroundingDINO：prompt 契约、默认类名拼接、tokenizer 可加载。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.assist.grounding_dino_onnx import (
    _PKG_TOKENIZER,
    default_prompt_from_class_names,
    is_grounding_xal_type,
    _load_tokenizer,
    _encode_text,
)
from app.services.assist import _resolve_detect_prompt
from app.core.errors import ValidationAppError


def _h(u: str) -> dict[str, str]:
    return {"X-User-Id": u}


def test_default_prompt_join() -> None:
    assert default_prompt_from_class_names(["helmet", "glove"]) == "helmet . glove"
    assert default_prompt_from_class_names(["  a  ", "", "b"]) == "a . b"
    assert default_prompt_from_class_names([]) == ""


def test_is_grounding_xal_type() -> None:
    assert is_grounding_xal_type("grounding_dino")
    assert is_grounding_xal_type("Grounding_DINO")
    assert not is_grounding_xal_type("yolo11")
    assert not is_grounding_xal_type(None)


def test_resolve_prompt_closed_set_allows_empty() -> None:
    assert (
        _resolve_detect_prompt(
            xal_type="yolo11", prompt=None, class_names=["a"]
        )
        is None
    )


def test_resolve_prompt_grounding_fallback_and_reject() -> None:
    assert (
        _resolve_detect_prompt(
            xal_type="grounding_dino",
            prompt=None,
            class_names=["helmet", "glove"],
        )
        == "helmet . glove"
    )
    assert (
        _resolve_detect_prompt(
            xal_type="grounding_dino",
            prompt="  person  ",
            class_names=[],
        )
        == "person"
    )
    with pytest.raises(ValidationAppError):
        _resolve_detect_prompt(
            xal_type="grounding_dino", prompt=None, class_names=[]
        )


def test_tokenizer_package_file_exists_and_encodes() -> None:
    assert _PKG_TOKENIZER.is_file(), f"missing {_PKG_TOKENIZER}"
    _load_tokenizer.cache_clear()
    tok = _load_tokenizer()
    tokenized, masks, pos, caption = _encode_text("helmet . glove", tok, 256)
    assert caption.endswith(".")
    assert tokenized["input_ids"].shape[0] == 1
    assert masks.ndim == 3
    assert pos.shape[0] == 1


def test_suggest_image_accepts_prompt_field_without_grounding_model(
    monkeypatch, tmp_path
) -> None:
    """闭集路径：带 prompt 也不应因字段本身 422；无目录模型仍明确失败。"""
    from fastapi.testclient import TestClient

    from app.main import app
    from app.core.config import get_settings
    from app.assist.detector import reset_assist_detector_cache
    from app.models.assist_model import AssistModel
    from app.db.session import SessionLocal
    from sqlalchemy import update

    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path / "empty"))
    get_settings.cache_clear()
    reset_assist_detector_cache()
    db = SessionLocal()
    try:
        db.execute(
            update(AssistModel)
            .where(AssistModel.kind == "detect")
            .values(enabled=False, is_default=False)
        )
        db.commit()
    finally:
        db.close()

    png = b"\x89PNG\r\n\x1a\n" + b"\x05" * 48
    with TestClient(app) as client:
        pid = client.post(
            "/api/v1/projects", json={"name": "gd"}, headers=_h("gd-u")
        ).json()["id"]
        lib = client.post(
            f"/api/v1/projects/{pid}/libraries",
            json={"name": "L"},
            headers=_h("gd-u"),
        ).json()["id"]
        asset = client.post(
            f"/api/v1/libraries/{lib}/assets",
            headers=_h("gd-u"),
            files={"file": ("a.png", png, "image/png")},
        ).json()["id"]
        ds = client.post(
            f"/api/v1/projects/{pid}/datasets",
            json={"name": "D", "enabled_annotation_types": ["rect"]},
            headers=_h("gd-u"),
        ).json()["id"]
        client.post(
            f"/api/v1/datasets/{ds}/assets",
            json={"asset_ids": [asset]},
            headers=_h("gd-u"),
        )
        r = client.post(
            f"/api/v1/datasets/{ds}/assist/suggest-image",
            headers=_h("gd-u"),
            json={
                "assetId": asset,
                "conf": 0.25,
                "iou": 0.45,
                "prompt": "person . dog",
            },
        )
        assert r.status_code == 422, r.text
        assert "模型管理" in r.json().get("detail", "")
    get_settings.cache_clear()
    reset_assist_detector_cache()


def test_grounding_predict_requires_prompt(tmp_path: Path) -> None:
    """无权重文件时构造器失败；有假文件时 predict 无 prompt 须 ValidationAppError。"""
    from app.assist.grounding_dino_onnx import GroundingDinoOnnxDetector

    missing = tmp_path / "no.onnx"
    with pytest.raises(ValidationAppError):
        GroundingDinoOnnxDetector(missing, model_id="t")

    # 假 onnx 无法建 session；用 mock session 测 prompt 校验
    fake = tmp_path / "fake.onnx"
    fake.write_bytes(b"not-onnx")
    det = GroundingDinoOnnxDetector.__new__(GroundingDinoOnnxDetector)
    det.model_id = "t"
    det.xal_type = "grounding_dino"
    det.class_names = []
    det.input_w = 1200
    det.input_h = 800
    det.text_threshold = 0.25
    det._session = MagicMock()
    det._tokenizer = _load_tokenizer()
    img = np.zeros((64, 64, 3), dtype=np.uint8)
    with pytest.raises(ValidationAppError, match="prompt"):
        det.predict(img, conf=0.3, prompt=None)
