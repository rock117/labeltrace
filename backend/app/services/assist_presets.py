"""官方辅助模型预设：列表与下载安装（源自 X-AnyLabeling 模型动物园）。"""

from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.assist.weights import resolve_weight, weights_dir
from app.core.errors import ConflictError, NotFoundError, ValidationAppError
from app.core.logging import get_logger
from app.db.session import SessionLocal
from app.db.soft_delete import INCLUDE_DELETED
from app.jobs.service import job_cancel_requested
from app.models.assist_model import AssistModel
from app.models.job import Job

logger = get_logger("labeltrace.assist.presets")

PresetJobMode = Literal["install", "download"]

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


def direct_download_files(preset: AssistPreset) -> list[PresetFile]:
    """可 urlretrieve 的直链文件（排除 HuggingFace 仓库页）。"""
    out: list[PresetFile] = []
    for f in preset.files:
        if f.role == "huggingface":
            continue
        if "huggingface.co/" in f.url and "/resolve/" not in f.url:
            continue
        out.append(f)
    return out


def download_preset_weights(preset: AssistPreset) -> None:
    """拉取缺失权重到 ASSIST_WEIGHTS_DIR（长 IO，调用方须已归还 DB 连接）。"""
    direct = direct_download_files(preset)
    if not preset.files:
        raise ValidationAppError("该预设没有可下载的权重 URL")
    if not direct:
        raise ValidationAppError(
            "该模型为 HuggingFace/远程服务 checkpoint，无 ONNX 直链；"
            "请复制地址后用 huggingface-cli / git-lfs 拉取，或待 LabelTrace 接入 Remote-Server"
        )
    for f in direct:
        resolve_weight(f.filename, f.url)


def _touch_preset_job(
    db: Session,
    job_id: UUID,
    *,
    progress: float,
    result: dict[str, Any],
) -> None:
    job = db.get(Job, job_id)
    if job is None:
        return
    job.progress = min(0.99, max(0.0, progress))
    job.result = result
    db.commit()


def run_assist_preset_job(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    """后台任务：下载官方预设权重；mode=install 时再登记目录。

    长 IO 不持有 Depends 会话；进度按文件更新；文件之间检查取消。
    """
    mode = str(payload.get("mode") or "download").strip()
    slug = str(payload.get("slug") or "").strip()
    actor_id = str(payload.get("actor_id") or "").strip()
    if mode not in ("install", "download"):
        raise ValidationAppError("mode 须为 install 或 download")
    preset = get_preset(slug)
    if preset is None:
        raise NotFoundError("预设模型不存在")
    if mode == "install":
        if not preset.runnable:
            raise ValidationAppError("该模型推理尚未接入，无法登记到标注目录")
        if preset.kind not in ("detect", "segment"):
            raise ValidationAppError("预设 kind 无效，无法登记到标注目录")

    direct = direct_download_files(preset)
    if not direct:
        raise ValidationAppError(
            "该模型无 ONNX/权重直链，无法后台下载；请复制 HuggingFace 地址手动拉取"
        )

    total = len(direct)
    downloaded: list[str] = []
    for i, f in enumerate(direct):
        db = SessionLocal()
        try:
            if job_cancel_requested(db, job_id):
                raise ConflictError("任务已取消")
            _touch_preset_job(
                db,
                job_id,
                progress=(i / total) if total else 0.0,
                result={
                    "mode": mode,
                    "slug": preset.slug,
                    "phase": "download",
                    "current": f.filename,
                    "done": i,
                    "total": total,
                },
            )
        finally:
            db.close()
        resolve_weight(f.filename, f.url)
        downloaded.append(f.filename)

    assist_model_id: str | None = None
    if mode == "install":
        db = SessionLocal()
        try:
            if job_cancel_requested(db, job_id):
                raise ConflictError("任务已取消")
            _touch_preset_job(
                db,
                job_id,
                progress=0.95,
                result={
                    "mode": mode,
                    "slug": preset.slug,
                    "phase": "register",
                    "downloaded": downloaded,
                    "total": total,
                },
            )
            row = register_preset(db, preset=preset, actor_id=actor_id or "system")
            assist_model_id = str(row.id)
        finally:
            db.close()

    return {
        "mode": mode,
        "slug": preset.slug,
        "downloaded": downloaded,
        "files_ready": True,
        "assist_model_id": assist_model_id,
        "display_name": preset.display_name,
    }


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

    existing = db.execute(
        select(AssistModel).where(AssistModel.slug == preset.slug),
        execution_options=INCLUDE_DELETED,
    ).scalar_one_or_none()
    if existing is not None and int(existing.is_deleted or 0) == 0:
        raise ConflictError("该预设已安装，可在列表中启用或设为默认")

    if existing is not None:
        # 软删后同 slug：恢复并刷新定位
        existing.is_deleted = 0
        existing.deleted_at = None
        existing.deleted_by = None
        existing.display_name = preset.display_name
        existing.kind = preset.kind
        existing.weight_path = weight_path
        existing.weight_url = weight_url
        existing.description = preset.description or None
        existing.source = "preset"
        existing.enabled = True
        existing.is_default = False
        row = existing
    else:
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
