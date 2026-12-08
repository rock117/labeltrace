"""从 X-AnyLabeling（客户端 ONNX 动物园）+ X-AnyLabeling-Server（Remote-Server）
拉取配置，生成 assist/presets.json。

用法（在 backend 目录，需网络）:
  python scripts/sync_xal_presets.py

说明：WeVisOne-VL / Xiaomi-Lens 等不在客户端 models.yaml，而在 Server 的
configs/auto_labeling/，且默认在 Server models.yaml 里注释掉；须单独合并。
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
SERVER_API = (
    "https://api.github.com/repos/CVHub520/X-AnyLabeling-Server/"
    "contents/configs/auto_labeling"
)
SERVER_CFG_BASE = (
    "https://raw.githubusercontent.com/CVHub520/X-AnyLabeling-Server/main/"
    "configs/auto_labeling/"
)

# Server 模型展示用厂商（无法从 yaml 读到 provider 时）
SERVER_PROVIDER = {
    "wevisone_vl": "Tencent",
    "xiaomi_lens": "Xiaomi",
    "qwen3vl_caption_transformers": "Alibaba",
    "qwen3vl_grounding_transformers": "Alibaba",
    "qwen3vl_caption_api": "Alibaba",
    "paddleocr_vl_1_5": "PaddlePaddle",
    "pp_doclayout_v3": "PaddlePaddle",
    "ppocr_layoutstructv3_vl_1_5": "PaddlePaddle",
    "segment_anything_2": "Meta",
    "segment_anything_3": "Meta",
    "segment_anything_3_video": "Meta",
    "segment_anything_3_1_video": "Meta",
    "glm_4_6v_grounding_api": "Zhipu",
}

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


def hf_files(model_path: str) -> list[dict]:
    """HuggingFace repo id → 可复制的页面链接（非整包直链）。"""
    mp = (model_path or "").strip()
    if not mp or mp.startswith("http://") or mp.startswith("https://"):
        if mp.startswith("http"):
            name = unquote(Path(urlparse(mp).path).name) or "checkpoint"
            return [{"filename": name, "url": mp, "role": None}]
        return []
    # org/name
    if "/" in mp and " " not in mp:
        return [
            {
                "filename": mp.replace("/", "__") + ".hf",
                "url": f"https://huggingface.co/{mp}",
                "role": "huggingface",
            }
        ]
    return []


def provider_from_hf(model_path: str, model_id: str) -> str:
    if model_id in SERVER_PROVIDER:
        return SERVER_PROVIDER[model_id]
    mp = (model_path or "").lower()
    if "tencent" in mp or "wevis" in mp:
        return "Tencent"
    if "xiaomi" in mp or "seerray" in mp:
        return "Xiaomi"
    if "qwen" in mp or "alibaba" in mp:
        return "Alibaba"
    if "paddle" in mp:
        return "PaddlePaddle"
    return "Remote-Server"


def fetch_server_presets() -> tuple[list[dict], list[str]]:
    """合并 X-AnyLabeling-Server 侧模型（含 WeVisOne-VL）。"""
    out: list[dict] = []
    errors: list[str] = []
    try:
        listing = json.loads(fetch(SERVER_API))
    except (urllib.error.URLError, OSError, json.JSONDecodeError) as e:
        return [], [f"server listing: {e}"]
    names = [
        x["name"]
        for x in listing
        if isinstance(x, dict) and str(x.get("name", "")).endswith(".yaml")
    ]
    # 跳过与客户端动物园重复的纯 YOLO 样例（Server 里也有 yolo11n 等）
    skip = {
        "yolo11n.yaml",
        "yolo11n_obb.yaml",
        "yolo11n_pose.yaml",
        "yolo11n_seg.yaml",
        "yolo11n_track.yaml",
        "yolo11s.yaml",
        "yoloe_26s_seg.yaml",
        "yoloe_26s_seg_pf.yaml",
        "segment_anything_2.yaml",  # 客户端已有 SAM2 ONNX
    }
    for name in names:
        if name in skip:
            continue
        try:
            cfg = yaml.safe_load(fetch(SERVER_CFG_BASE + name)) or {}
        except (urllib.error.URLError, OSError, yaml.YAMLError) as e:
            errors.append(f"server:{name}: {e}")
            continue
        if not isinstance(cfg, dict):
            continue
        mid = str(cfg.get("model_id") or Path(name).stem).strip()
        display = str(cfg.get("display_name") or mid).strip()
        params = cfg.get("params") if isinstance(cfg.get("params"), dict) else {}
        model_path = str(params.get("model_path") or "").strip()
        files = hf_files(model_path)
        # 也可能有 http 直链字段
        files.extend(collect_files(params))
        # 去重 filename
        seen: set[str] = set()
        uniq: list[dict] = []
        for f in files:
            if f["filename"] in seen:
                continue
            seen.add(f["filename"])
            uniq.append(f)
        files = uniq
        provider = provider_from_hf(model_path, mid)
        out.append(
            {
                "slug": slugify(mid),
                "display_name": display,
                "kind": "other",
                "provider": provider,
                "xal_type": f"remote_server:{mid}",
                "runnable": False,
                "description": (
                    "X-AnyLabeling-Server Remote-Server 模型"
                    f"（checkpoint={model_path or '?'}）。"
                    "官网需启用 Server 并取消注释 models.yaml 中对应项；"
                    "LabelTrace 推理暂未接入。"
                ),
                "files": files,
            }
        )
        time.sleep(0.03)
    return out, errors


def is_runnable(xal_type: str, kind: str, files: list[dict]) -> bool:
    t = (xal_type or "").strip().lower()
    if not files:
        return False
    # 当前实现：检测 YOLO 系单权重；分割 SAM2 / SAM1 族双 ONNX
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
        "rtdetr",
        "rtdetrv2",
        "u_rtdetr",
        "yolov5_seg",
        "yolov8_seg",
        "yolo11_seg",
        "yolov5_obb",
        "yolov8_obb",
        "yolo11_obb",
        "yolov5_cls",
        "yolov8_cls",
        "yolo11_cls",
    }:
        if len(files) != 1:
            return False
        return True
    if kind == "segment" and t in {
        "segment_anything_2",
        "segment_anything",
        "edge_sam",
    }:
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

    print("fetch X-AnyLabeling-Server configs …")
    server_presets, server_errs = fetch_server_presets()
    errors.extend(server_errs)
    by_slug = {p["slug"]: p for p in presets}
    for sp in server_presets:
        # 不覆盖已有客户端 ONNX 条目
        if sp["slug"] in by_slug:
            continue
        presets.append(sp)
        by_slug[sp["slug"]] = sp
    print(f"  server added={len(server_presets)} (unique merge)")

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
