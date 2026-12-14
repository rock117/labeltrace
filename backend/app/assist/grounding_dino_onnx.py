"""GroundingDINO 量化 ONNX（对齐 X-AnyLabeling grounding_dino）。

ONNX 输入：img / input_ids / attention_mask / token_type_ids / position_ids / text_token_mask
输出：logits / boxes（归一化 cxcywh）。文本侧用 Bert WordPiece（tokenizers）。
"""

from __future__ import annotations

from functools import lru_cache
from pathlib import Path
from typing import Any

import cv2
import numpy as np

from app.assist.base import DetectBox
from app.core.errors import ValidationAppError
from app.core.logging import get_logger
from app.services.assist_settings import effective_assist_config

logger = get_logger("labeltrace.assist.grounding_dino")

_SPECIAL_TOKENS = [101, 102, 1012, 1029]
_IMAGE_MEAN = np.array([0.485, 0.456, 0.406], dtype=np.float32)
_IMAGE_STD = np.array([0.229, 0.224, 0.225], dtype=np.float32)
_MAX_TEXT_LEN = 256
_DEFAULT_INPUT_W = 1200
_DEFAULT_INPUT_H = 800
_DEFAULT_TEXT_THRESHOLD = 0.25

_TOKENIZER_NAME = "bert_base_uncased_tokenizer.json"
_PKG_TOKENIZER = Path(__file__).resolve().parent / "data" / _TOKENIZER_NAME


def _ort_session(model_path: Path):
    try:
        import onnxruntime as ort
    except ImportError as e:
        raise ValidationAppError(
            "未安装 onnxruntime，无法运行 GroundingDINO 辅助"
        ) from e
    device = effective_assist_config()["assist_ort_device"]
    providers = ["CPUExecutionProvider"]
    if device in ("cuda", "gpu"):
        providers = ["CUDAExecutionProvider", "CPUExecutionProvider"]
    return ort.InferenceSession(str(model_path), providers=providers)


def _resolve_tokenizer_path() -> Path:
    # 优先包装内文件，避免为找 tokenizer 去连 DB（effective_assist_config）
    candidates: list[Path] = [_PKG_TOKENIZER]
    try:
        from app.core.config import get_settings

        weights_dir = (get_settings().assist_weights_dir or "").strip()
        if weights_dir:
            candidates.insert(0, Path(weights_dir) / _TOKENIZER_NAME)
    except Exception:
        logger.debug("grounding_dino_tokenizer_env_weights_skip", exc_info=True)
    for p in candidates:
        if p.is_file() and p.stat().st_size > 0:
            return p
    raise ValidationAppError(
        "缺少 Bert tokenizer（bert_base_uncased_tokenizer.json）；"
        "请放到 ASSIST_WEIGHTS_DIR 或确保包装内 app/assist/data 含该文件"
    )


@lru_cache(maxsize=1)
def _load_tokenizer():
    try:
        from tokenizers import Tokenizer
    except ImportError as e:
        raise ValidationAppError(
            "未安装 tokenizers，无法运行 GroundingDINO（pip install tokenizers）"
        ) from e
    path = _resolve_tokenizer_path()
    try:
        return Tokenizer.from_file(str(path))
    except Exception as e:
        logger.exception("grounding_dino_tokenizer_load_failed path=%s", path)
        raise ValidationAppError(f"无法加载 tokenizer：{path}") from e


def _sigmoid(x: np.ndarray) -> np.ndarray:
    return 1.0 / (1.0 + np.exp(-x))


def _get_caption(text_prompt: str) -> str:
    caption = text_prompt.lower().strip()
    if not caption.endswith("."):
        caption = caption + "."
    return caption


def _generate_masks(
    tokenized: dict[str, np.ndarray], special_tokens: list[int]
) -> tuple[np.ndarray, np.ndarray]:
    input_ids = tokenized["input_ids"]
    bs, num_token = input_ids.shape
    special_tokens_mask = np.zeros((bs, num_token), dtype=bool)
    for special_token in special_tokens:
        special_tokens_mask |= input_ids == special_token
    idxs = np.argwhere(special_tokens_mask)
    attention_mask = np.eye(num_token, dtype=bool).reshape(1, num_token, num_token)
    attention_mask = np.tile(attention_mask, (bs, 1, 1))
    position_ids = np.zeros((bs, num_token), dtype=int)
    previous_col = 0
    for i in range(idxs.shape[0]):
        row, col = idxs[i]
        if (col == 0) or (col == num_token - 1):
            attention_mask[row, col, col] = True
            position_ids[row, col] = 0
        else:
            attention_mask[
                row, previous_col + 1 : col + 1, previous_col + 1 : col + 1
            ] = True
            position_ids[row, previous_col + 1 : col + 1] = np.arange(
                0, col - previous_col
            )
            previous_col = col
    return attention_mask, position_ids


def _encode_text(text_prompt: str, tokenizer: Any, max_text_len: int):
    caption = _get_caption(str(text_prompt))
    raw = tokenizer.encode(caption)
    tokenized = {
        "input_ids": np.array([raw.ids], dtype=np.int64),
        "token_type_ids": np.array([raw.type_ids], dtype=np.int64),
        "attention_mask": np.array([raw.attention_mask]),
    }
    text_self_attention_masks, position_ids = _generate_masks(
        tokenized, _SPECIAL_TOKENS
    )
    if text_self_attention_masks.shape[1] > max_text_len:
        text_self_attention_masks = text_self_attention_masks[
            :, :max_text_len, :max_text_len
        ]
        position_ids = position_ids[:, :max_text_len]
        tokenized["input_ids"] = tokenized["input_ids"][:, :max_text_len]
        tokenized["attention_mask"] = tokenized["attention_mask"][:, :max_text_len]
        tokenized["token_type_ids"] = tokenized["token_type_ids"][:, :max_text_len]
    return tokenized, text_self_attention_masks, position_ids, caption


def _phrase_token_ranges(
    input_ids: np.ndarray, special_token_ids: set[int]
) -> list[tuple[int, int]]:
    ranges: list[tuple[int, int]] = []
    start_idx: int | None = None
    for i, token_id in enumerate(input_ids):
        if int(token_id) in special_token_ids:
            if start_idx is not None:
                ranges.append((start_idx, i))
            start_idx = None
        else:
            if start_idx is None:
                start_idx = i
    return ranges


def _phrases_from_posmap(
    posmap: np.ndarray, tokenized: dict[str, np.ndarray], tokenizer: Any
) -> str:
    posmap = posmap.copy()
    posmap[0:1] = False
    posmap[255:] = False
    non_zero_idx = np.where(posmap)[0]
    token_ids = [int(tokenized["input_ids"][i]) for i in non_zero_idx]
    return tokenizer.decode(token_ids)


def _rescale_boxes(boxes: np.ndarray, img_h: int, img_w: int) -> np.ndarray:
    out = []
    for box in boxes:
        converted = box * np.array([img_w, img_h, img_w, img_h], dtype=np.float64)
        converted[:2] -= converted[2:] / 2
        converted[2:] += converted[:2]
        out.append(converted)
    return np.array(out, dtype=np.float64)


def _decode_predictions(
    logits: np.ndarray,
    boxes: np.ndarray,
    caption: str,
    tokenizer: Any,
    box_threshold: float,
    text_threshold: float,
) -> tuple[np.ndarray, list[list[Any]]]:
    logits_filt = _sigmoid(np.squeeze(logits, 0))
    boxes_filt = np.squeeze(boxes, 0)
    filt_mask = logits_filt.max(axis=1) > box_threshold
    logits_filt = logits_filt[filt_mask]
    boxes_filt = boxes_filt[filt_mask]

    raw = tokenizer.encode(caption)
    tokenized = {
        "input_ids": np.array(raw.ids, dtype=np.int64),
        "token_type_ids": np.array(raw.type_ids, dtype=np.int64),
        "attention_mask": np.array(raw.attention_mask),
    }
    special_token_ids = set(_SPECIAL_TOKENS)
    num_tokens = len(tokenized["input_ids"])
    phrase_ranges = _phrase_token_ranges(tokenized["input_ids"], special_token_ids)

    pred_phrases: list[list[Any]] = []
    for logit in logits_filt:
        posmap = logit > text_threshold
        pred_phrase = _phrases_from_posmap(posmap, tokenized, tokenizer)
        if not pred_phrase or "##" in pred_phrase:
            best_phrase_score = -np.inf
            best_phrase_range = None
            for start_idx, end_idx in phrase_ranges:
                phrase_score = float(logit[start_idx:end_idx].max()) if end_idx > start_idx else -np.inf
                if phrase_score > best_phrase_score:
                    best_phrase_score = phrase_score
                    best_phrase_range = (start_idx, end_idx)
            if best_phrase_range:
                fallback_posmap = np.zeros(num_tokens, dtype=bool)
                fallback_posmap[best_phrase_range[0] : best_phrase_range[1]] = True
                pred_phrase = _phrases_from_posmap(
                    fallback_posmap, tokenized, tokenizer
                )
        pred_phrases.append([pred_phrase.strip(), float(logit.max())])
    return boxes_filt, pred_phrases


def is_grounding_xal_type(xal_type: str | None) -> bool:
    return (xal_type or "").strip().lower() == "grounding_dino"


def default_prompt_from_class_names(names: list[str]) -> str:
    """数据集类名 → Grounding 提示：A . B . C"""
    parts = [n.strip() for n in names if n and str(n).strip()]
    return " . ".join(parts)


class GroundingDinoOnnxDetector:
    """开放词汇检测；predict 必须带非空 prompt。"""

    def __init__(
        self,
        model_path: Path,
        model_id: str | None = None,
        *,
        xal_type: str | None = None,
        input_width: int = _DEFAULT_INPUT_W,
        input_height: int = _DEFAULT_INPUT_H,
        text_threshold: float = _DEFAULT_TEXT_THRESHOLD,
    ):
        self.model_id = model_id or model_path.stem
        self.xal_type = (xal_type or "").strip() or "grounding_dino"
        self.class_names: list[str] = []
        self.input_w = int(input_width)
        self.input_h = int(input_height)
        self.text_threshold = float(text_threshold)
        if not model_path.is_file() or model_path.stat().st_size <= 0:
            logger.error(
                "grounding_dino_weight_missing path=%s model_id=%s",
                model_path,
                self.model_id,
            )
            raise ValidationAppError(f"AI 辅助检测权重不存在：{model_path}")
        self._session = _ort_session(model_path)
        self._tokenizer = _load_tokenizer()
        # 若 ONNX 固定输入尺寸则覆盖默认
        for inp in self._session.get_inputs():
            if inp.name == "img" and len(inp.shape) >= 4:
                h, w = inp.shape[2], inp.shape[3]
                if isinstance(h, int) and isinstance(w, int) and h > 0 and w > 0:
                    self.input_h, self.input_w = int(h), int(w)
                break
        logger.info(
            "grounding_dino_loaded model_id=%s path=%s input=%sx%s",
            self.model_id,
            model_path,
            self.input_w,
            self.input_h,
        )

    def predict(
        self,
        image_bgr: np.ndarray,
        *,
        conf: float = 0.25,
        iou: float = 0.45,
        prompt: str | None = None,
    ) -> list[DetectBox]:
        del iou  # GroundingDINO 端到端，无 NMS
        text = (prompt or "").strip()
        if not text:
            raise ValidationAppError("GroundingDINO 需要非空文本提示 prompt")
        if image_bgr is None or image_bgr.size == 0:
            return []
        try:
            image_rgb = cv2.cvtColor(image_bgr, cv2.COLOR_BGR2RGB)
            img_h, img_w = image_rgb.shape[:2]
            blob = cv2.resize(
                image_rgb, (self.input_w, self.input_h), interpolation=cv2.INTER_LINEAR
            )
            blob = blob.astype(np.float32) / 255.0
            blob = (blob - _IMAGE_MEAN) / _IMAGE_STD
            blob = np.transpose(blob, (2, 0, 1))[None, ...].astype(np.float32)

            tokenized, text_masks, position_ids, caption = _encode_text(
                text, self._tokenizer, _MAX_TEXT_LEN
            )
            feeds: dict[str, Any] = {}
            name_map = {i.name: i.name for i in self._session.get_inputs()}
            # 按会话实际输入名填充
            values = {
                "img": blob,
                "input_ids": np.asarray(tokenized["input_ids"], dtype=np.int64),
                "attention_mask": np.asarray(
                    tokenized["attention_mask"], dtype=bool
                ),
                "token_type_ids": np.asarray(
                    tokenized["token_type_ids"], dtype=np.int64
                ),
                "position_ids": np.asarray(position_ids, dtype=np.int64),
                "text_token_mask": np.asarray(text_masks, dtype=bool),
            }
            for k, v in values.items():
                if k in name_map:
                    feeds[k] = v
                else:
                    # 兼容偶发别名
                    alt = next((n for n in name_map if n.endswith(k) or k in n), None)
                    if alt:
                        feeds[alt] = v
            missing = [n.name for n in self._session.get_inputs() if n.name not in feeds]
            if missing:
                raise ValidationAppError(
                    f"GroundingDINO ONNX 缺少输入：{', '.join(missing)}"
                )

            outputs = self._session.run(None, feeds)
            if len(outputs) < 2:
                raise ValidationAppError("GroundingDINO ONNX 输出异常（期望 logits+boxes）")
            # 常见顺序 logits, boxes
            logits, boxes = outputs[0], outputs[1]
            out_names = [o.name.lower() for o in self._session.get_outputs()]
            if len(out_names) >= 2 and "box" in out_names[0] and "logit" in out_names[1]:
                boxes, logits = outputs[0], outputs[1]

            boxes_filt, pred_phrases = _decode_predictions(
                logits,
                boxes,
                caption,
                self._tokenizer,
                box_threshold=float(conf),
                text_threshold=self.text_threshold,
            )
            if boxes_filt.size == 0:
                return []
            scaled = _rescale_boxes(boxes_filt, img_h, img_w)
            result: list[DetectBox] = []
            for box, phrase_info in zip(scaled, pred_phrases):
                label, score = phrase_info[0], float(phrase_info[1])
                x1, y1, x2, y2 = (float(box[0]), float(box[1]), float(box[2]), float(box[3]))
                x1 = max(0.0, min(x1, float(img_w)))
                x2 = max(0.0, min(x2, float(img_w)))
                y1 = max(0.0, min(y1, float(img_h)))
                y2 = max(0.0, min(y2, float(img_h)))
                if x2 <= x1 or y2 <= y1:
                    continue
                result.append(
                    DetectBox(
                        xyxy=(x1, y1, x2, y2),
                        score=score,
                        class_name=str(label or "").strip() or "object",
                        class_index=0,
                    )
                )
            return result
        except ValidationAppError:
            raise
        except Exception as e:
            logger.exception(
                "grounding_dino_infer_failed model_id=%s err=%s",
                self.model_id,
                e,
            )
            raise ValidationAppError(f"GroundingDINO 推理失败：{e}") from e


def reset_grounding_dino_cache() -> None:
    _load_tokenizer.cache_clear()
