"""官方辅助模型预设：列表与下载安装（源自 X-AnyLabeling 模型动物园）。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.assist.weights import resolve_weight, weights_dir
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.models.assist_model import AssistModel

logger = get_logger("labeltrace.assist.presets")

_PRESETS_PATH = Path(__file__).resolve().parents[1] / "assist" / "presets.json"


@dataclass(frozen=True)
class PresetFile:
    filename: str
    url: str
    role: str | None = None


@dataclass(frozen=True)
class AssistPreset:
    slug: str
    display_name: str
    kind: str
    provider: str
    xal_type: str | None
    runnable: bool
    description: str
    files: tuple[PresetFile, ...]


@lru_cache
def load_presets() -> tuple[AssistPreset, ...]:
    raw = json.loads(_PRESETS_PATH.read_text(encoding="utf-8"))
    out: list[AssistPreset] = []
    for item in raw:
        files = tuple(
            PresetFile(
                filename=str(f["filename"]),
                url=str(f["url"]),
                role=(str(f["role"]) if f.get("role") else None),
            )
            for f in item.get("files") or []
        )
        out.append(
            AssistPreset(
                slug=str(item["slug"]),
                display_name=str(item["display_name"]),
                kind=str(item.get("kind") or "other"),
                provider=str(item.get("provider") or "Others"),
                xal_type=(str(item["xal_type"]) if item.get("xal_type") else None),
                runnable=bool(item.get("runnable")),
                description=str(item.get("description") or ""),
                files=files,
            )
        )
    return tuple(out)


def get_preset(slug: str) -> AssistPreset | None:
    key = slug.strip()
    for p in load_presets():
        if p.slug == key:
            return p
    return None


def list_presets_with_status(db: Session) -> list[dict[str, Any]]:
    installed = {
        r.slug: r
        for r in db.scalars(
            select(AssistModel).where(AssistModel.source == "preset")
        ).all()
    }
    items: list[dict[str, Any]] = []
    for p in load_presets():
        row = installed.get(p.slug)
        if p.files:
            local_ok = all(
                (weights_dir() / f.filename).is_file()
                and (weights_dir() / f.filename).stat().st_size > 0
                for f in p.files
            )
        else:
            local_ok = False
        items.append(
            {
                "slug": p.slug,
                "display_name": p.display_name,
                "kind": p.kind,
                "provider": p.provider,
                "xal_type": p.xal_type,
                "runnable": p.runnable,
                "description": p.description,
                "files": [
                    {"filename": f.filename, "url": f.url, "role": f.role}
                    for f in p.files
                ],
                "installed": row is not None,
                "enabled": bool(row.enabled) if row is not None else False,
                "assist_model_id": str(row.id) if row is not None else None,
                "files_ready": local_ok,
            }
        )
    return items


def download_preset_weights(preset: AssistPreset) -> None:
    """拉取缺失权重到 ASSIST_WEIGHTS_DIR（长 IO，调用方须已归还 DB 连接）。

    HuggingFace 仓库页 / API 型链接不可整包直链下载，须跳过并提示复制地址。
    """
    if not preset.files:
        raise ValidationAppError("该预设没有可下载的权重 URL")
    direct: list[PresetFile] = []
    for f in preset.files:
        if f.role == "huggingface":
            continue
        if "huggingface.co/" in f.url and "/resolve/" not in f.url:
            continue
        direct.append(f)
    if not direct:
        raise ValidationAppError(
            "该模型为 HuggingFace/远程服务 checkpoint，无 ONNX 直链；"
            "请复制地址后用 huggingface-cli / git-lfs 拉取，或待 LabelTrace 接入 Remote-Server"
        )
    for f in direct:
        resolve_weight(f.filename, f.url)


def register_preset(
    db: Session, *, preset: AssistPreset, actor_id: str
) -> AssistModel:
    """登记 source=preset、enabled=true。须 runnable 且 kind 为 detect/segment。"""
    if not preset.runnable:
        raise ValidationAppError(
            "该模型推理尚未接入 LabelTrace，请先「下载权重」或复制地址手动下载"
        )
    if preset.kind not in ("detect", "segment"):
        raise ValidationAppError("预设 kind 无效，无法登记到标注目录")
    if not preset.files:
        raise ValidationAppError("该预设没有权重文件")

    existing = db.scalar(
        select(AssistModel).where(AssistModel.slug == preset.slug)
    )
    if existing is not None:
        raise ConflictError("该预设已安装，可在列表中启用或设为默认")

    if preset.kind == "detect":
        primary = preset.files[0]
        weight_path = primary.filename
        weight_url = primary.url
    else:
        enc = next((f for f in preset.files if f.role == "encoder"), None)
        if enc is None:
            enc = next(
                (f for f in preset.files if ".encoder." in f.filename),
                None,
            )
        if enc is None:
            raise ValidationAppError("分割预设缺少 encoder 文件定义")
        weight_path = enc.filename
        weight_url = enc.url

    row = AssistModel(
        id=uuid4(),
        slug=preset.slug,
        display_name=preset.display_name,
        kind=preset.kind,
        weight_path=weight_path,
        weight_url=weight_url,
        description=preset.description or None,
        source="preset",
        enabled=True,
        is_default=False,
        sort_order=0,
    )
    db.add(row)
    try:
        db.commit()
    except IntegrityError as e:
        db.rollback()
        raise ConflictError("slug 已存在") from e
    db.refresh(row)
    logger.info(
        "assist_preset_installed slug=%s kind=%s id=%s actor=%s",
        preset.slug,
        preset.kind,
        row.id,
        actor_id,
    )
    return row
