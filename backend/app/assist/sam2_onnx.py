"""SAM2 ONNX 点选分割（改编自 X-AnyLabeling __base__/sam2.py）。"""

from __future__ import annotations

from collections import OrderedDict
from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.assist.base import SegmentResult
from app.assist.weights import sam_decoder_path, sam_encoder_path
from app.services.assist_settings import effective_assist_config
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.sam2")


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


class _Encoder:
    def __init__(self, path: Path) -> None:
        self.session = _create_session(path)
        inputs = self.session.get_inputs()
        self.input_names = [i.name for i in inputs]
        shape = inputs[0].shape
        self.input_height = int(shape[2]) if isinstance(shape[2], int) else 1024
        self.input_width = int(shape[3]) if isinstance(shape[3], int) else 1024
        self.input_shape = (3, self.input_height, self.input_width)
        self.output_names = [o.name for o in self.session.get_outputs()]

    def __call__(self, image_bgr: np.ndarray):
        img = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB).astype(np.float32) / 255.0
        resized = cv2.resize(
            img, (self.input_width, self.input_height), interpolation=cv2.INTER_LINEAR
        )
        tensor = resized.transpose(2, 0, 1)
        mean = np.array([0.485, 0.456, 0.406], dtype=np.float32)[:, None, None]
        std = np.array([0.229, 0.224, 0.225], dtype=np.float32)[:, None, None]
        tensor = (tensor - mean) / std
        blob = tensor[None].astype(np.float32)
        outs = self.session.run(self.output_names, {self.input_names[0]: blob})
        return outs[0], outs[1], outs[2]


class _Decoder:
    def __init__(self, path: Path, encoder_hw: tuple[int, int]) -> None:
        self.session = _create_session(path)
        self.encoder_input_size = encoder_hw
        self.orig_im_size = encoder_hw
        self.scale_factor = 4
        self.input_names = [i.name for i in self.session.get_inputs()]
        self.output_names = [o.name for o in self.session.get_outputs()]

    def set_image_size(self, orig: tuple[int, int]) -> None:
        self.orig_im_size = orig

    def __call__(self, image_embed, feats0, feats1, points, labels):
        coords = np.asarray(points, dtype=np.float32)[None, ...]
        labs = np.asarray(labels, dtype=np.float32)[None, ...]
        coords = coords.copy()
        coords[..., 0] = coords[..., 0] / self.orig_im_size[1] * self.encoder_input_size[1]
        coords[..., 1] = coords[..., 1] / self.orig_im_size[0] * self.encoder_input_size[0]
        num = labs.shape[0]
        mask_input = np.zeros(
            (
                num,
                1,
                self.encoder_input_size[0] // self.scale_factor,
                self.encoder_input_size[1] // self.scale_factor,
            ),
            dtype=np.float32,
        )
        has_mask = np.array([0], dtype=np.float32)
        feeds = {
            self.input_names[0]: image_embed,
            self.input_names[1]: feats0,
            self.input_names[2]: feats1,
            self.input_names[3]: coords.astype(np.float32),
            self.input_names[4]: labs.astype(np.float32),
            self.input_names[5]: mask_input,
            self.input_names[6]: has_mask,
        }
        # 兼容不同导出顺序：按名称填
        if len(self.input_names) != 7:
            named = {
                "image_embed": image_embed,
                "image_embeddings": image_embed,
                "high_res_feats_0": feats0,
                "high_res_feats_1": feats1,
                "point_coords": coords.astype(np.float32),
                "point_labels": labs.astype(np.float32),
                "mask_input": mask_input,
                "has_mask_input": has_mask,
            }
            feeds = {}
            for name in self.input_names:
                key = name
                if key not in named:
                    # 尝试模糊
                    low = name.lower()
                    if "embed" in low:
                        key = "image_embed"
                    elif "feat" in low and "0" in low:
                        key = "high_res_feats_0"
                    elif "feat" in low and "1" in low:
                        key = "high_res_feats_1"
                    elif "coord" in low:
                        key = "point_coords"
                    elif "label" in low:
                        key = "point_labels"
                    elif "has_mask" in low:
                        key = "has_mask_input"
                    elif "mask" in low:
                        key = "mask_input"
                feeds[name] = named[key]
        outs = self.session.run(self.output_names, feeds)
        scores = outs[1].squeeze()
        masks = outs[0][0]
        if scores.ndim == 0:
            best = masks[0] if masks.ndim == 3 else masks
            score = float(scores)
        else:
            idx = int(np.argmax(scores))
            best = masks[idx]
            score = float(scores[idx])
        best = cv2.resize(
            best, (self.orig_im_size[1], self.orig_im_size[0]), interpolation=cv2.INTER_LINEAR
        )
        return best, score


def _mask_to_geometry(mask: np.ndarray, output: str, epsilon: float = 0.001) -> SegmentResult | None:
    m = (mask > 0.0).astype(np.uint8) * 255
    contours, _ = cv2.findContours(m, cv2.RETR_EXTERNAL, cv2.CHAIN_APPROX_NONE)
    if not contours:
        return None
    contour = max(contours, key=cv2.contourArea)
    if cv2.contourArea(contour) < 4:
        return None
    if output == "polygon":
        eps = epsilon * cv2.arcLength(contour, True)
        approx = cv2.approxPolyDP(contour, eps, True).reshape(-1, 2)
        if len(approx) < 3:
            return None
        points = [[float(p[0]), float(p[1])] for p in approx]
        return SegmentResult(kind="polygon", points=points)
    x, y, w, h = cv2.boundingRect(contour)
    return SegmentResult(
        kind="rect",
        bbox=[float(x), float(y), float(x + w), float(y + h)],
    )


class Sam2OnnxSegmentor:
    def __init__(
        self,
        encoder_path: Path | None = None,
        decoder_path: Path | None = None,
        model_id: str | None = None,
    ):
        enc = encoder_path or sam_encoder_path()
        dec = decoder_path or sam_decoder_path()
        self.model_id = model_id or effective_assist_config()["assist_sam_model_id"]
        self._encoder = _Encoder(enc)
        self._decoder = _Decoder(
            dec, (self._encoder.input_height, self._encoder.input_width)
        )
        self._cache = _LRU(4)
        logger.info("sam2_onnx_loaded model_id=%s", self.model_id)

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
            try:
                feats0, feats1, image_embed = self._encoder(image_bgr)
            except Exception as e:
                logger.exception("sam2_encode_failed")
                raise ValidationAppError(f"SAM2 编码失败：{e}") from e
            emb = {
                "high_res_feats_0": feats0,
                "high_res_feats_1": feats1,
                "image_embedding": image_embed,
                "original_size": (h, w),
            }
            self._cache.put(key, emb)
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
        if not points:
            return []
        self._decoder.set_image_size(emb["original_size"])
        try:
            mask, score = self._decoder(
                emb["image_embedding"],
                emb["high_res_feats_0"],
                emb["high_res_feats_1"],
                points,
                labels,
            )
        except Exception as e:
            logger.exception("sam2_decode_failed")
            raise ValidationAppError(f"SAM2 解码失败：{e}") from e
        out_mode = "polygon" if output == "polygon" else "rect"
        geom = _mask_to_geometry(mask, out_mode)
        if geom is None:
            return []
        geom.score = score
        return [geom]


@lru_cache(maxsize=4)
def _load_sam_segmentor(
    encoder_str: str,
    decoder_str: str,
    model_id: str,
) -> Sam2OnnxSegmentor:
    enc = Path(encoder_str)
    dec = Path(decoder_str)
    if not enc.is_file() or enc.stat().st_size <= 0:
        logger.error("assist_sam_encoder_missing path=%s model_id=%s", enc, model_id)
        raise ValidationAppError(f"AI 辅助分割 encoder 不存在：{enc}")
    if not dec.is_file() or dec.stat().st_size <= 0:
        logger.error("assist_sam_decoder_missing path=%s model_id=%s", dec, model_id)
        raise ValidationAppError(f"AI 辅助分割 decoder 不存在：{dec}")
    return Sam2OnnxSegmentor(
        encoder_path=enc,
        decoder_path=dec,
        model_id=model_id,
    )


def get_sam_segmentor(
    *,
    encoder_path: Path | None = None,
    decoder_path: Path | None = None,
    model_id: str | None = None,
) -> Sam2OnnxSegmentor:
    """缓存 key 含路径与 model_id，换模型不串权重。"""
    if encoder_path is None or decoder_path is None:
        enc = sam_encoder_path() if encoder_path is None else Path(encoder_path)
        dec = sam_decoder_path() if decoder_path is None else Path(decoder_path)
        mid = model_id or effective_assist_config()["assist_sam_model_id"]
    else:
        enc = Path(encoder_path)
        dec = Path(decoder_path)
        mid = model_id or enc.stem
    return _load_sam_segmentor(str(enc.resolve()), str(dec.resolve()), mid)


def reset_sam_cache() -> None:
    _load_sam_segmentor.cache_clear()
