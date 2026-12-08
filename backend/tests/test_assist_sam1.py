"""SAM1 点选：假 ORT session 验证 encode→decode→几何。"""

from __future__ import annotations

from pathlib import Path
from unittest.mock import MagicMock

import numpy as np
import pytest

from app.assist.sam1_onnx import Sam1OnnxSegmentor
from app.assist.segmentor import _family, get_assist_segmentor, reset_assist_segmentor_cache


def test_family_routing() -> None:
    assert _family("segment_anything") == "sam1"
    assert _family("edge_sam") == "sam1"
    assert _family("segment_anything_2") == "sam2"
    assert _family(None) == "sam2"


def test_sam1_predict_with_fake_sessions(tmp_path: Path, monkeypatch) -> None:
    enc = tmp_path / "a.encoder.onnx"
    dec = tmp_path / "a.decoder.onnx"
    enc.write_bytes(b"e")
    dec.write_bytes(b"d")

    enc_sess = MagicMock()
    enc_inp = MagicMock()
    enc_inp.name = "input"
    enc_inp.shape = [1, 3, 684, 1024]  # NCHW
    enc_sess.get_inputs.return_value = [enc_inp]
    # embedding (1, 256, 64, 64) 典型
    emb = np.zeros((1, 256, 64, 64), dtype=np.float32)
    enc_sess.run.return_value = [emb]

    dec_sess = MagicMock()
    for name in (
        "image_embeddings",
        "point_coords",
        "point_labels",
        "mask_input",
        "has_mask_input",
        "orig_im_size",
    ):
        inp = MagicMock()
        inp.name = name
        # accumulate
    dec_inputs = []
    for name in (
        "image_embeddings",
        "point_coords",
        "point_labels",
        "mask_input",
        "has_mask_input",
        "orig_im_size",
    ):
        m = MagicMock()
        m.name = name
        dec_inputs.append(m)
    dec_sess.get_inputs.return_value = dec_inputs
    # masks (1, 1, H, W), scores (1, 1)
    mask = np.zeros((1, 1, 684, 1024), dtype=np.float32)
    mask[0, 0, 100:200, 100:200] = 1.0
    scores = np.array([[0.9]], dtype=np.float32)
    dec_sess.run.return_value = [mask, scores, np.zeros(1)]

    sessions = iter([enc_sess, dec_sess])
    monkeypatch.setattr(
        "app.assist.sam1_onnx._create_session", lambda _p: next(sessions)
    )

    seg = Sam1OnnxSegmentor(
        encoder_path=enc,
        decoder_path=dec,
        model_id="sam-b",
        xal_type="segment_anything",
    )
    img = np.zeros((480, 640, 3), dtype=np.uint8)
    out = seg.predict(
        img,
        [{"type": "point", "data": [320, 240], "label": 1}],
        output="rect",
    )
    assert len(out) == 1
    assert out[0].kind == "rect"
    assert out[0].bbox is not None
    assert out[0].score == pytest.approx(0.9)


def test_get_assist_segmentor_sam1(tmp_path: Path, monkeypatch) -> None:
    enc = tmp_path / "b.encoder.onnx"
    dec = tmp_path / "b.decoder.onnx"
    enc.write_bytes(b"e")
    dec.write_bytes(b"d")
    fake = MagicMock()
    monkeypatch.setattr(
        "app.assist.segmentor.Sam1OnnxSegmentor",
        lambda **kw: fake,
    )
    reset_assist_segmentor_cache()
    got = get_assist_segmentor(
        encoder_path=enc,
        decoder_path=dec,
        model_id="x",
        xal_type="segment_anything",
    )
    assert got is fake
    reset_assist_segmentor_cache()
