"""按 xal_type 选择点选分割后端（SAM2 默认；SAM1 / EdgeSAM 等走 sam1）。"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path

from app.assist.base import AssistSegmentor
from app.assist.sam1_onnx import Sam1OnnxSegmentor, reset_sam1_cache
from app.assist.sam2_onnx import Sam2OnnxSegmentor, reset_sam_cache
from app.assist.weights import sam_decoder_path, sam_encoder_path
from app.core.config import get_settings
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.segmentor")

# 与 X-AnyLabeling SegmentAnythingONNX 协议兼容的类型
_SAM1_TYPES = frozenset(
    {
        "segment_anything",
        "edge_sam",
        "sam_hq",
        "efficientvit_sam",
        "sam_med2d",
    }
)
_SAM2_TYPES = frozenset({"segment_anything_2", "segment_anything_2_video"})


def _family(xal_type: str | None) -> str:
    xt = (xal_type or "").strip().lower()
    if xt in _SAM1_TYPES or xt.startswith("mobile_sam"):
        return "sam1"
    if xt in _SAM2_TYPES or xt.startswith("segment_anything_2"):
        return "sam2"
    # 无提示：默认现网 SAM2（ENV / 既有权重）
    return "sam2"


@lru_cache(maxsize=8)
def _load(
    enc_str: str, dec_str: str, model_id: str, xal_type: str, family: str
) -> AssistSegmentor:
    enc, dec = Path(enc_str), Path(dec_str)
    if not enc.is_file() or enc.stat().st_size <= 0:
        logger.error("assist_sam_encoder_missing path=%s model_id=%s", enc, model_id)
        raise ValidationAppError(f"AI 辅助分割 encoder 不存在：{enc}")
    if not dec.is_file() or dec.stat().st_size <= 0:
        logger.error("assist_sam_decoder_missing path=%s model_id=%s", dec, model_id)
        raise ValidationAppError(f"AI 辅助分割 decoder 不存在：{dec}")
    if family == "sam1":
        return Sam1OnnxSegmentor(
            encoder_path=enc,
            decoder_path=dec,
            model_id=model_id,
            xal_type=xal_type or None,
        )
    return Sam2OnnxSegmentor(
        encoder_path=enc, decoder_path=dec, model_id=model_id
    )


def get_assist_segmentor(
    *,
    encoder_path: Path | None = None,
    decoder_path: Path | None = None,
    model_id: str | None = None,
    xal_type: str | None = None,
) -> AssistSegmentor:
    if encoder_path is None or decoder_path is None:
        enc = sam_encoder_path() if encoder_path is None else Path(encoder_path)
        dec = sam_decoder_path() if decoder_path is None else Path(decoder_path)
        mid = model_id or get_settings().assist_sam_model_id
    else:
        enc = Path(encoder_path)
        dec = Path(decoder_path)
        mid = model_id or enc.stem
    xt = (xal_type or "").strip()
    fam = _family(xt)
    logger.debug(
        "assist_segmentor_resolve model_id=%s xal_type=%s family=%s",
        mid,
        xt or None,
        fam,
    )
    return _load(str(enc.resolve()), str(dec.resolve()), mid, xt, fam)


def reset_assist_segmentor_cache() -> None:
    _load.cache_clear()
    reset_sam_cache()
    reset_sam1_cache()
