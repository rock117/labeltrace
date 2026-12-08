"""从 X-AnyLabeling 拉取 models.yaml + 各模型配置，生成 assist/presets.json。

用法（在 backend 目录，需网络）:
  python scripts/sync_xal_presets.py
"""

from __future__ import annotations

import json
import re
import time
import urllib.error
import urllib.request
from pathlib import Path
from urllib.parse import unquote, urlparse

import yaml

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / "app" / "assist" / "presets.json"
MODELS_URL = (
    "https://raw.githubusercontent.com/CVHub520/X-AnyLabeling/main/"
    "anylabeling/configs/models.yaml"
)
CFG_BASE = (
    "https://raw.githubusercontent.com/CVHub520/X-AnyLabeling/main/"
    "anylabeling/configs/auto_labeling/"
)

# LabelTrace 当前可跑的 X-AnyLabeling type（其余进目录但 runnable=false）
RUNNABLE_TYPES = frozenset(
    {
        "yolov5",
        "yolov6",
        "yolov7",
        "yolov8",
        "yolov9",
        "yolov10",
        "yolo11",
        "yolo12",
        "yolo",
        "segment_anything_2",
        "segment_anything_2_video",  # 权重可下；视频路径暂不接标注台
    }
)

# type → kind（标注台只认 detect/segment；其它为 other）
SEGMENT_TYPES = frozenset(
    {
        "segment_anything",
        "segment_anything_2",
        "segment_anything_2_video",
        "sam_hq",
        "sam_med2d",
        "edge_sam",
        "mobile_sam",
        "efficientvit_sam",
        "sam3",
    }
)
DETECT_TYPES = frozenset(
    {
        "yolov5",
        "yolov6",
        "yolov7",
        "yolov8",
        "yolov9",
        "yolov10",
        "yolo11",
        "yolo12",
        "yolo",
        "yolox",
        "yolo_nas",
        "damo_yolo",
        "gold_yolo",
        "rtdetr",
        "rtdetrv2",
        "dfine",
        "rfdetr",
        "doclayout_yolo",
        "hyper_yolo",
    }
)

URL_KEYS = (
    "model_path",
    "encoder_model_path",
    "decoder_model_path",
    "encoder_path",
    "decoder_path",
    "det_model_path",
    "rec_model_path",
    "cls_model_path",
    "sam_encoder_model_path",
    "sam_decoder_model_path",
    "clip_model_path",
    "tokenizer_path",
    "text_encoder_path",
    "visual_encoder_path",
)


def fetch(url: str) -> str:
    req = urllib.request.Request(
        url,
        headers={"User-Agent": "labeltrace-preset-sync/1.0"},
    )
    with urllib.request.urlopen(req, timeout=60) as resp:  # noqa: S310
        return resp.read().decode("utf-8", errors="replace")


def cfg_name(config_file: str) -> str:
    # ":/yolov8n.yaml" → yolov8n.yaml
    name = config_file.strip()
    if name.startswith(":/" ):
        name = name[2:]
    return Path(name).name


def slugify(model_name: str) -> str:
    s = model_name.strip().lower()
    s = re.sub(r"[^a-z0-9_-]+", "-", s)
    return s.strip("-")[:64] or "model"


def kind_for(xal_type: str) -> str:
    t = (xal_type or "").strip().lower()
    if t in SEGMENT_TYPES or "segment_anything" in t or t.startswith("sam"):
        return "segment"
    if t in DETECT_TYPES or t.startswith("yolo"):
        return "detect"
    return "other"


def role_for(key: str, filename: str) -> str | None:
    k = key.lower()
    n = filename.lower()
    if "encoder" in k or ".encoder." in n:
        return "encoder"
    if "decoder" in k or ".decoder." in n:
        return "decoder"
    if "det" in k:
        return "det"
    if "rec" in k:
        return "rec"
    if "cls" in k:
        return "cls"
    return None


def collect_files(cfg: dict) -> list[dict]:
    files: list[dict] = []
    seen: set[str] = set()
    for key in URL_KEYS:
        val = cfg.get(key)
        if not isinstance(val, str):
            continue
        url = val.strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        path = urlparse(url).path
        filename = unquote(Path(path).name) or f"{key}.bin"
        if filename in seen:
            continue
        seen.add(filename)
        files.append(
            {
                "filename": filename,
                "url": url,
                "role": role_for(key, filename),
            }
        )
    # 扫其它 http 字段
    for key, val in cfg.items():
        if key in URL_KEYS or not isinstance(val, str):
            continue
        url = val.strip()
        if not (url.startswith("http://") or url.startswith("https://")):
            continue
        if not any(
            url.lower().endswith(ext)
            for ext in (".onnx", ".pt", ".pth", ".engine", ".bin", ".param", ".xml")
        ):
            # 仍收录明显模型 URL
            if "releases/download" not in url and "huggingface" not in url:
                continue
        path = urlparse(url).path
        filename = unquote(Path(path).name) or f"{key}.bin"
        if filename in seen:
            continue
        seen.add(filename)
        files.append(
            {
                "filename": filename,
                "url": url,
                "role": role_for(key, filename),
            }
        )
    return files


def is_runnable(xal_type: str, kind: str, files: list[dict]) -> bool:
    t = (xal_type or "").strip().lower()
    if not files:
        return False
    # 当前实现：检测 YOLO 系单权重；分割 SAM2 双 ONNX
    if kind == "detect" and t in {
        "yolov5",
        "yolov6",
        "yolov7",
        "yolov8",
        "yolov9",
        "yolov10",
        "yolo11",
        "yolo12",
        "yolo",
    }:
        # 组合/跟踪/姿态等复杂 yaml 往往不止一条主权重或 type 变体
        if any(
            x in t
            for x in ()
        ):
            pass
        # 多文件或非标准 → 暂不可跑
        if len(files) != 1:
            return False
        return True
    if kind == "segment" and t in {"segment_anything_2"}:
        roles = {f.get("role") for f in files}
        return "encoder" in roles and "decoder" in roles
    return False


def main() -> None:
    print("fetch models.yaml …")
    models = yaml.safe_load(fetch(MODELS_URL))
    assert isinstance(models, list)
    presets: list[dict] = []
    errors: list[str] = []

    for i, entry in enumerate(models):
        name = str(entry.get("model_name") or "").strip()
        cfg_file = str(entry.get("config_file") or "").strip()
        if not name or not cfg_file:
            continue
        # API / 远程服务型无本地权重
        if name.startswith("remote_server") or name.startswith("grounding_dino_api"):
            continue
        if name.startswith("florence2"):
            # 多为本地/HF 特殊加载，跳过无直链的
            pass
        yaml_name = cfg_name(cfg_file)
        url = CFG_BASE + yaml_name
        try:
            raw = fetch(url)
            cfg = yaml.safe_load(raw) or {}
        except (urllib.error.URLError, OSError, yaml.YAMLError) as e:
            errors.append(f"{name}: {e}")
            time.sleep(0.05)
            continue
        if not isinstance(cfg, dict):
            errors.append(f"{name}: config not mapping")
            continue

        xal_type = str(cfg.get("type") or "").strip()
        provider = str(cfg.get("provider") or "Others").strip() or "Others"
        display = str(cfg.get("display_name") or name).strip()
        files = collect_files(cfg)
        kind = kind_for(xal_type)
        # 组合模型（det+sam 等）标 other，避免误装
        combo_markers = (
            "_sam",
            "_ram",
            "botsort",
            "bytetrack",
            "tracktrack",
            "worldv2",
            "sahi",
            "_pose",
            "_obb",
            "_cls",
            "_seg",
            "dwpose",
            "open_vision",
            "groundingdino",
        )
        if any(m in name.lower() for m in combo_markers) and kind == "detect":
            # yolov8n-seg 等纯分割导出仍可能是 yolov8 type — 保留 kind，runnable 靠文件数
            pass
        if xal_type.endswith("_track") or "tracker" in xal_type:
            kind = "other"

        runnable = is_runnable(xal_type, kind, files)
        # 更严：带 pose/obb/cls/seg/track 的 slug 默认不可跑（当前只有框检测 + SAM2 点选）
        low = name.lower()
        if runnable and any(
            x in low
            for x in (
                "pose",
                "_obb",
                "_cls",
                "_seg",
                "botsort",
                "bytetrack",
                "track",
                "sahi",
                "world",
                "oiv7",
                "ram",
                "_sam",
                "dwpose",
                "face",
            )
        ):
            runnable = False
        if runnable and kind == "detect" and xal_type not in {
            "yolov5",
            "yolov6",
            "yolov7",
            "yolov8",
            "yolov9",
            "yolov10",
            "yolo11",
            "yolo12",
            "yolo",
        }:
            runnable = False

        desc_parts = [f"X-AnyLabeling type={xal_type or '?'}"]
        if not runnable:
            desc_parts.append("LabelTrace 推理暂未接入，可先下载权重。")
        presets.append(
            {
                "slug": slugify(name),
                "display_name": display,
                "kind": kind,
                "provider": provider,
                "xal_type": xal_type or None,
                "runnable": runnable,
                "description": " ".join(desc_parts),
                "files": files,
            }
        )
        if (i + 1) % 20 == 0:
            print(f"  … {i + 1}/{len(models)}")
        time.sleep(0.03)

    # 稳定排序：provider → display_name
    presets.sort(key=lambda p: (p["provider"].lower(), p["display_name"].lower()))

    OUT.write_text(
        json.dumps(presets, ensure_ascii=False, indent=2) + "\n",
        encoding="utf-8",
    )
    runnable_n = sum(1 for p in presets if p["runnable"])
    with_files = sum(1 for p in presets if p["files"])
    print(
        f"wrote {OUT} presets={len(presets)} with_files={with_files} "
        f"runnable={runnable_n} errors={len(errors)}"
    )
    for e in errors[:20]:
        print("  err:", e)


if __name__ == "__main__":
    main()
