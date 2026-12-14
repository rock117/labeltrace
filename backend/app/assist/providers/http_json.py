"""HTTP JSON 驱动：按 docs/guides/Assist-HTTP-JSON接口.md 调用远程。"""

from __future__ import annotations

import base64
import os
from typing import Any

import cv2
import httpx
import numpy as np

from app.assist.providers.base import AssistProposal, ProviderContext
from app.core.errors import ValidationAppError
from app.core.logging import get_logger

logger = get_logger("labeltrace.assist.provider.http_json")

DRIVER_ID = "http_json"


def _encode_jpeg_b64(image_bgr: np.ndarray) -> tuple[str, int, int]:
    ok, buf = cv2.imencode(".jpg", image_bgr)
    if not ok:
        raise ValidationAppError("无法编码图像为 JPEG")
    h, w = image_bgr.shape[:2]
    return base64.b64encode(buf.tobytes()).decode("ascii"), int(w), int(h)


def _auth_headers(options: dict[str, Any]) -> dict[str, str]:
    env_name = (options.get("api_key_env") or "").strip()
    if not env_name:
        return {}
    token = (os.environ.get(env_name) or "").strip()
    if not token:
        logger.error("assist_http_api_key_env_empty env=%s", env_name)
        raise ValidationAppError(
            f"远程推理未配置密钥环境变量 {env_name}"
        )
    return {"Authorization": f"Bearer {token}"}


def _parse_items(raw: Any) -> list[AssistProposal]:
    if not isinstance(raw, dict):
        raise ValidationAppError("远程推理响应须为 JSON 对象")
    items = raw.get("items")
    if items is None:
        raise ValidationAppError("远程推理响应缺少 items")
    if not isinstance(items, list):
        raise ValidationAppError("远程推理 items 须为数组")
    out: list[AssistProposal] = []
    for it in items:
        if not isinstance(it, dict):
            continue
        typ = str(it.get("type") or "rect")
        hint = str(it.get("labelHint") or it.get("label_hint") or "")
        score = it.get("score")
        score_f = float(score) if score is not None else None
        cid = it.get("classId") or it.get("class_id")
        cid_s = str(cid) if cid else None
        if typ == "polygon":
            pts = it.get("points") or []
            out.append(
                AssistProposal(
                    type="polygon",
                    points=pts,
                    score=score_f,
                    label_hint=hint,
                    class_id=cid_s,
                )
            )
        elif typ == "obb":
            out.append(
                AssistProposal(
                    type="obb",
                    cx=float(it["cx"]),
                    cy=float(it["cy"]),
                    w=float(it["w"]),
                    h=float(it["h"]),
                    angle=float(it.get("angle") or 0),
                    score=score_f,
                    label_hint=hint,
                    class_id=cid_s,
                )
            )
        elif typ == "classification":
            out.append(
                AssistProposal(
                    type="classification",
                    score=score_f,
                    label_hint=hint,
                    class_id=cid_s,
                )
            )
        else:
            bbox = it.get("bbox")
            if not isinstance(bbox, (list, tuple)) or len(bbox) < 4:
                logger.warning("assist_http_skip_bad_bbox item=%s", it)
                continue
            out.append(
                AssistProposal(
                    type="rect",
                    bbox=[float(bbox[0]), float(bbox[1]), float(bbox[2]), float(bbox[3])],
                    score=score_f,
                    label_hint=hint,
                    class_id=cid_s,
                )
            )
    return out


class HttpJsonAssistProvider:
    """可复用驱动；provider_id 为模型行上的集成名。"""

    def __init__(self, ctx: ProviderContext) -> None:
        self._ctx = ctx
        self.provider_id = ctx.provider_id
        opts = ctx.options or {}
        base = (opts.get("base_url") or opts.get("baseUrl") or "").rstrip("/")
        if not base:
            raise ValidationAppError(
                f"远程 Provider「{ctx.provider_id}」未配置 provider_options.base_url"
            )
        self._base = base
        self._timeout = float(opts.get("timeout_s") or opts.get("timeoutS") or 60)
        self._remote_model = (
            opts.get("remote_model_id")
            or opts.get("remoteModelId")
            or ctx.model_id
        )
        self._headers = _auth_headers(opts)

    def _post(self, path: str, body: dict[str, Any]) -> dict[str, Any]:
        url = f"{self._base}{path}"
        try:
            with httpx.Client(timeout=self._timeout) as client:
                resp = client.post(url, json=body, headers=self._headers)
        except httpx.TimeoutException as e:
            logger.exception(
                "assist_http_timeout provider=%s url=%s", self.provider_id, url
            )
            raise ValidationAppError(
                f"远程推理超时（{self.provider_id}）"
            ) from e
        except httpx.HTTPError as e:
            logger.exception(
                "assist_http_transport_failed provider=%s url=%s",
                self.provider_id,
                url,
            )
            raise ValidationAppError(
                f"远程推理连接失败（{self.provider_id}）"
            ) from e
        if resp.status_code >= 400:
            detail = ""
            try:
                detail = str((resp.json() or {}).get("detail") or "")
            except Exception:
                detail = (resp.text or "")[:200]
            logger.error(
                "assist_http_error provider=%s status=%s detail=%s",
                self.provider_id,
                resp.status_code,
                detail,
            )
            raise ValidationAppError(
                detail or f"远程推理失败 HTTP {resp.status_code}（{self.provider_id}）"
            )
        try:
            data = resp.json()
        except Exception as e:
            logger.exception(
                "assist_http_bad_json provider=%s", self.provider_id
            )
            raise ValidationAppError("远程推理响应不是合法 JSON") from e
        if not isinstance(data, dict):
            raise ValidationAppError("远程推理响应须为 JSON 对象")
        return data

    def detect(
        self,
        image_bgr: Any,
        *,
        conf: float,
        iou: float,
        enabled_types: list[str],
        prompt: str | None = None,
    ) -> list[AssistProposal]:
        del enabled_types  # 远程自行决定类型；Facade 再按数据集过滤/映射
        b64, w, h = _encode_jpeg_b64(image_bgr)
        body: dict[str, Any] = {
            "modelId": self._remote_model,
            "conf": conf,
            "iou": iou,
            "imageWidth": w,
            "imageHeight": h,
            "image": {"mimeType": "image/jpeg", "base64": b64},
        }
        if prompt is not None and str(prompt).strip():
            body["prompt"] = str(prompt).strip()
        data = self._post("/v1/detect", body)
        return _parse_items(data)

    def segment_click(
        self,
        image_bgr: Any,
        marks: list[dict[str, Any]],
        *,
        output: str,
        cache_key: str | None = None,
    ) -> list[AssistProposal]:
        del cache_key
        b64, w, h = _encode_jpeg_b64(image_bgr)
        data = self._post(
            "/v1/segment-click",
            {
                "modelId": self._remote_model,
                "output": output,
                "imageWidth": w,
                "imageHeight": h,
                "image": {"mimeType": "image/jpeg", "base64": b64},
                "marks": marks,
            },
        )
        return _parse_items(data)
