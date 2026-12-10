"""SAM1 / MobileSAM / EdgeSAM 点选（改编自 X-AnyLabeling sam_onnx.SegmentAnythingONNX）。"""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.assist.base import SegmentResult
from app.assist.sam2_onnx import _mask_to_geometry
from app.assist.weights import sam_decoder_path, sam_encoder_path
from app.services.assist_settings import effective_assist_config
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.sam1")


def _create_session(path: Path):
    try:
        import onnxruntime as ort
    except ImportError as e:
        raise ValidationAppError(
            "未安装 onnxruntime，无法运行 AI 点选辅助"
        ) from e
    device = effective_assist_config()["assist_ort_device"]
    providers = ["CPUExecutionProvider"]
    if device in ("cuda", "gpu"):
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    providers = [p for p in providers if p != "TensorrtExecutionProvider"]
    opts = ort.SessionOptions()
    opts.log_severity_level = 3
    return ort.InferenceSession(str(path), providers=providers, sess_options=opts)


class _LRU(OrderedDict):
    def __init__(self, capacity: int = 4):
        super().__init__()
        self.capacity = capacity

    def get_item(self, key: str):
        if key not in self:
            return None
        self.move_to_end(key)
        return self[key]

    def put(self, key: str, value: Any) -> None:
        self[key] = value
        self.move_to_end(key)
        while len(self) > self.capacity:
            self.popitem(last=False)


def _preprocess_shape(oldh: int, oldw: int, long_side: int) -> tuple[int, int]:
    scale = long_side * 1.0 / max(oldh, oldw)
    newh, neww = oldh * scale, oldw * scale
    return int(newh + 0.5), int(neww + 0.5)


def _apply_coords(
    coords: np.ndarray, original_size: tuple[int, int], target_length: int
) -> np.ndarray:
    old_h, old_w = original_size
    new_h, new_w = _preprocess_shape(old_h, old_w, target_length)
    out = deepcopy(coords).astype(float)
    out[..., 0] = out[..., 0] * (new_w / old_w)
    out[..., 1] = out[..., 1] * (new_h / old_h)
    return out


class Sam1OnnxSegmentor:
    """SAM1 双 ONNX：encoder 出 embedding；decoder 吃 points → mask。"""

    def __init__(
        self,
        encoder_path: Path | None = None,
        decoder_path: Path | None = None,
        model_id: str | None = None,
        *,
        xal_type: str | None = None,
    ):
        enc = encoder_path or sam_encoder_path()
        dec = decoder_path or sam_decoder_path()
        self.model_id = model_id or effective_assist_config()["assist_sam_model_id"]
        self.xal_type = (xal_type or "").strip() or "segment_anything"
        self.target_size = 1024
        # 与 X-AnyLabeling 默认一致；(H, W)
        self.input_size = (684, 1024)
        self._encoder = _create_session(enc)
        self._decoder = _create_session(dec)
        self._encoder_input = self._encoder.get_inputs()[0].name
        # 若导出声明了固定输入尺寸则采用（兼容 NCHW / NHWC）
        shape = self._encoder.get_inputs()[0].shape
        if len(shape) >= 4:
            s1, s2, s3 = shape[1], shape[2], shape[3]
            if (
                isinstance(s1, int)
                and s1 == 3
                and isinstance(s2, int)
                and isinstance(s3, int)
                and s3 > 3
            ):
                self.input_size = (int(s2), int(s3))  # NCHW
            elif (
                isinstance(s3, int)
                and s3 == 3
                and isinstance(s1, int)
                and isinstance(s2, int)
                and s1 > 3
            ):
                self.input_size = (int(s1), int(s2))  # NHWC
            elif (
                isinstance(s2, int)
                and isinstance(s3, int)
                and s2 > 3
                and s3 > 3
            ):
                self.input_size = (int(s2), int(s3))
        self._cache = _LRU(4)
        logger.info(
            "sam1_onnx_loaded model_id=%s xal_type=%s input=%s",
            self.model_id,
            self.xal_type,
            self.input_size,
        )

    def _encode(self, image_bgr: np.ndarray) -> dict[str, Any]:
        # XAL 对 SAM1 走 RGB（qt_img_to_rgb）；此处 BGR→RGB
        cv_image = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
        original_size = cv_image.shape[:2]
        scale_x = self.input_size[1] / cv_image.shape[1]
        scale_y = self.input_size[0] / cv_image.shape[0]
        scale = min(scale_x, scale_y)
        transform_matrix = np.array(
            [[scale, 0, 0], [0, scale, 0], [0, 0, 1]], dtype=np.float32
        )
        warped = cv2.warpAffine(
            cv_image,
            transform_matrix[:2],
            (self.input_size[1], self.input_size[0]),
            flags=cv2.INTER_LINEAR,
        )
        try:
            outs = self._encoder.run(
                None, {self._encoder_input: warped.astype(np.float32)}
            )
        except Exception as e:
            logger.exception("sam1_encode_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"SAM1 编码失败：{e}") from e
        return {
            "image_embedding": outs[0],
            "original_size": original_size,
            "transform_matrix": transform_matrix,
        }

    def _marks_to_points(
        self, marks: list[dict[str, Any]]
    ) -> tuple[np.ndarray, np.ndarray]:
        points: list[list[float]] = []
        labels: list[float] = []
        for mark in marks:
            t = mark.get("type")
            data = mark.get("data")
            if t == "point" and data and len(data) >= 2:
                points.append([float(data[0]), float(data[1])])
                labels.append(float(mark.get("label", 1)))
            elif t == "rectangle" and data and len(data) >= 4:
                points.append([float(data[0]), float(data[1])])
                points.append([float(data[2]), float(data[3])])
                labels.extend([2.0, 3.0])
        return np.asarray(points, dtype=np.float32), np.asarray(
            labels, dtype=np.float32
        )

    def _decode(self, embedding: dict[str, Any], marks: list[dict[str, Any]]):
        input_points, input_labels = self._marks_to_points(marks)
        if input_points.size == 0:
            return None, None
        transform_matrix = embedding["transform_matrix"]
        original_size = embedding["original_size"]

        onnx_coord = np.concatenate(
            [input_points, np.array([[0.0, 0.0]], dtype=np.float32)], axis=0
        )[None, :, :]
        onnx_label = np.concatenate(
            [input_labels, np.array([-1.0], dtype=np.float32)], axis=0
        )[None, :].astype(np.float32)
        onnx_coord = _apply_coords(
            onnx_coord, self.input_size, self.target_size
        ).astype(np.float32)
        onnx_coord = np.concatenate(
            [
                onnx_coord,
                np.ones((1, onnx_coord.shape[1], 1), dtype=np.float32),
            ],
            axis=2,
        )
        onnx_coord = np.matmul(onnx_coord, transform_matrix.T)
        onnx_coord = onnx_coord[:, :, :2].astype(np.float32)

        onnx_mask_input = np.zeros((1, 1, 256, 256), dtype=np.float32)
        onnx_has_mask_input = np.zeros(1, dtype=np.float32)
        feeds = {
            "image_embeddings": embedding["image_embedding"],
            "point_coords": onnx_coord,
            "point_labels": onnx_label,
            "mask_input": onnx_mask_input,
            "has_mask_input": onnx_has_mask_input,
            "orig_im_size": np.array(self.input_size, dtype=np.float32),
        }
        # 按 session 实际输入名对齐
        named = dict(feeds)
        named["image_embed"] = embedding["image_embedding"]
        actual: dict[str, np.ndarray] = {}
        for inp in self._decoder.get_inputs():
            n = inp.name
            if n in named:
                actual[n] = named[n]
            elif "embed" in n.lower():
                actual[n] = embedding["image_embedding"]
            elif "coord" in n.lower():
                actual[n] = onnx_coord
            elif "label" in n.lower():
                actual[n] = onnx_label
            elif "has_mask" in n.lower():
                actual[n] = onnx_has_mask_input
            elif "mask" in n.lower():
                actual[n] = onnx_mask_input
            elif "size" in n.lower() or "orig" in n.lower():
                actual[n] = np.array(self.input_size, dtype=np.float32)
            else:
                raise ValidationAppError(f"SAM1 decoder 未知输入：{n}")
        try:
            masks, scores, *_rest = self._decoder.run(None, actual)
        except Exception as e:
            logger.exception("sam1_decode_failed model_id=%s", self.model_id)
            raise ValidationAppError(f"SAM1 解码失败：{e}") from e

        inv = np.linalg.inv(transform_matrix)
        # masks: (1, K, H, W) → 取最佳
        m = masks
        if m.ndim == 4:
            sc = np.asarray(scores).reshape(-1)
            idx = int(np.argmax(sc)) if sc.size else 0
            mask = m[0, idx]
            score = float(sc[idx]) if sc.size else 1.0
        else:
            mask = m[0] if m.ndim == 3 else m
            score = float(np.asarray(scores).reshape(-1)[0])
        mask = cv2.warpAffine(
            mask,
            inv[:2],
            (original_size[1], original_size[0]),
            flags=cv2.INTER_LINEAR,
        )
        return mask, score

    def predict(
        self,
        image_bgr: np.ndarray,
        marks: list[dict[str, Any]],
        *,
        output: str = "rect",
        cache_key: str | None = None,
    ) -> list[SegmentResult]:
        if image_bgr is None or image_bgr.size == 0 or not marks:
            return []
        h, w = image_bgr.shape[:2]
        key = cache_key or f"{h}x{w}"
        emb = self._cache.get_item(key)
        if emb is None:
            emb = self._encode(image_bgr)
            self._cache.put(key, emb)
        mask, score = self._decode(emb, marks)
        if mask is None:
            return []
        out_mode = "polygon" if output == "polygon" else "rect"
        geom = _mask_to_geometry(mask, out_mode)
        if geom is None:
            return []
        geom.score = score
        return [geom]


@lru_cache(maxsize=4)
def _load_sam1(
    encoder_str: str, decoder_str: str, model_id: str, xal_type: str
) -> Sam1OnnxSegmentor:
    return Sam1OnnxSegmentor(
        encoder_path=Path(encoder_str),
        decoder_path=Path(decoder_str),
        model_id=model_id,
        xal_type=xal_type or None,
    )


def reset_sam1_cache() -> None:
    _load_sam1.cache_clear()
