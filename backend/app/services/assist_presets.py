"""官方辅助模型预设：列表与下载安装（源自 X-AnyLabeling 模型动物园）。"""

from __future__ import annotations

import json
import time
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any, Literal
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from app.assist.weights import (
    format_bytes,
    format_speed,
    probe_content_length,
    resolve_weight,
    weights_dir,
)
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


def catalog_model_download_targets(row: AssistModel) -> list[PresetFile]:
    """目录项可后台从官方 URL 拉取的文件列表；无可拉直链则空。"""
    if (row.source or "") == "preset":
        preset = get_preset(row.slug)
        if preset is not None:
            return direct_download_files(preset)
    wu = (row.weight_url or "").strip()
    if wu.startswith("http://") or wu.startswith("https://"):
        if "huggingface.co/" in wu and "/resolve/" not in wu:
            return []
        name = Path(row.weight_path or "weight.bin").name
        files = [PresetFile(filename=name, url=wu, role=None)]
        # 分割：若官方预设有同 slug，补 decoder
        if row.kind == "segment":
            preset = get_preset(row.slug)
            if preset is not None:
                return direct_download_files(preset)
        return files
    return []


def catalog_model_export_sources(
    row: AssistModel,
) -> list[tuple[str, Path | None, str | None, str | None]]:
    """应用内可导出的权重源。

    返回 [(filename, local_path|None, storage_backend|None, storage_key|None), ...]。
    优先 Blob；否则 ASSIST_WEIGHTS_DIR / 绝对路径已存在文件。
    """
    out: list[tuple[str, Path | None, str | None, str | None]] = []
    if row.storage_backend and row.storage_key:
        enc_name = Path(row.storage_key).name
        out.append((enc_name, None, row.storage_backend, row.storage_key))
        if row.kind == "segment" and ".encoder." in row.storage_key:
            dec_key = row.storage_key.replace(".encoder.", ".decoder.", 1)
            out.append((Path(dec_key).name, None, row.storage_backend, dec_key))
        return out

    raw = (row.weight_path or "").strip()
    if not raw:
        return []
    p = Path(raw).expanduser()
    candidates: list[Path] = []
    if p.is_file():
        candidates.append(p.resolve())
    else:
        name = p.name if p.suffix else raw
        local = weights_dir() / name
        if local.is_file():
            candidates.append(local.resolve())
        if row.kind == "segment":
            if name.endswith(".encoder.onnx"):
                dec = weights_dir() / name.replace(
                    ".encoder.onnx", ".decoder.onnx"
                )
                if dec.is_file():
                    candidates.append(dec.resolve())
            else:
                # stem
                stem = name
                if stem.endswith(".encoder.onnx"):
                    stem = stem[: -len(".encoder.onnx")]
                enc = weights_dir() / f"{stem}.encoder.onnx"
                dec = weights_dir() / f"{stem}.decoder.onnx"
                if enc.is_file():
                    candidates.append(enc.resolve())
                if dec.is_file():
                    candidates.append(dec.resolve())
    for c in candidates:
        out.append((c.name, c, None, None))
    return out


def catalog_model_downloadable(row: AssistModel) -> bool:
    """模型列表「从本应用下载」：Blob 或本地缓存中已有可读权重。"""
    return bool(catalog_model_export_sources(row))


def _materialize_blob_weights(
    *,
    catalog_id: UUID,
    storage_backend: str,
    storage_key: str,
    kind: str,
) -> list[str]:
    """upload/ml_model：把 Blob 权重落到 ASSIST_WEIGHTS_DIR。"""
    from app.storage.factory import get_blob_store

    store = get_blob_store(storage_backend)
    out_names: list[str] = []
    keys = [storage_key]
    if kind == "segment" and ".encoder." in storage_key:
        keys.append(storage_key.replace(".encoder.", ".decoder.", 1))
    for key in keys:
        name = Path(key).name
        dest = weights_dir() / name
        if dest.is_file() and dest.stat().st_size > 0:
            out_names.append(name)
            continue
        try:
            with store.local_file(key, suffix=Path(name).suffix or ".bin") as src:
                dest.write_bytes(Path(src).read_bytes())
        except Exception as e:
            logger.exception(
                "assist_catalog_blob_download_failed id=%s key=%s",
                catalog_id,
                key,
            )
            raise ValidationAppError(f"从存储拉取权重失败：{key}（{e}）") from e
        if not dest.is_file() or dest.stat().st_size <= 0:
            raise ValidationAppError(f"权重无效：{dest}")
        out_names.append(name)
    return out_names


def _download_url_entries(files: list[PresetFile]) -> list[dict[str, str]]:
    """任务详情展示用：文件名 + 下载 URL。"""
    return [
        {"filename": f.filename, "url": f.url}
        for f in files
        if (f.url or "").strip()
    ]


def _coerce_download_url_entries(raw: Any) -> list[dict[str, str]]:
    if not isinstance(raw, list):
        return []
    out: list[dict[str, str]] = []
    seen: set[str] = set()
    for item in raw:
        if not isinstance(item, dict):
            continue
        url = str(item.get("url") or "").strip()
        if not url or url in seen:
            continue
        seen.add(url)
        filename = str(item.get("filename") or "").strip() or (
            url.rsplit("/", 1)[-1] or url
        )
        out.append({"filename": filename, "url": url})
    return out


def resolve_assist_preset_download_urls(
    payload: dict[str, Any] | None,
    result: dict[str, Any] | None = None,
) -> list[dict[str, str]]:
    """从 payload / result / 预设 slug 解析权重下载地址（详情与重试补全用）。"""
    for bag in (result, payload):
        if not isinstance(bag, dict):
            continue
        found = _coerce_download_url_entries(bag.get("download_urls"))
        if found:
            return found
        current_url = str(bag.get("current_url") or "").strip()
        if current_url:
            current = str(bag.get("current") or "").strip() or (
                current_url.rsplit("/", 1)[-1] or current_url
            )
            return [{"filename": current, "url": current_url}]

    slug = ""
    if isinstance(payload, dict):
        slug = str(payload.get("slug") or "").strip()
    if not slug and isinstance(result, dict):
        slug = str(result.get("slug") or "").strip()
    if slug:
        preset = get_preset(slug)
        if preset is not None:
            return _download_url_entries(direct_download_files(preset))
    return []


def enrich_assist_preset_job_payload(
    payload: dict[str, Any] | None,
    *,
    result: dict[str, Any] | None = None,
) -> dict[str, Any]:
    """返回带 download_urls 的 payload 副本（不写库）。"""
    out = dict(payload or {})
    if _coerce_download_url_entries(out.get("download_urls")):
        return out
    urls = resolve_assist_preset_download_urls(out, result)
    if urls:
        out["download_urls"] = urls
    return out


def _download_file_list(
    job_id: UUID,
    *,
    mode: str,
    slug: str,
    files: list[PresetFile],
) -> list[str]:
    """按文件下载；job.result 含字节进度（大小 / 已下）。DB 仅短会话更新。"""
    total = len(files)
    downloaded: list[str] = []
    url_entries = _download_url_entries(files)
    # 开局探测各文件 Content-Length（失败则为 None）
    sizes: list[int | None] = []
    for f in files:
        db = SessionLocal()
        try:
            if job_cancel_requested(db, job_id):
                raise ConflictError("任务已取消")
            _touch_preset_job(
                db,
                job_id,
                progress=0.0,
                result={
                    "mode": mode,
                    "slug": slug,
                    "phase": "probe",
                    "current": f.filename,
                    "current_url": f.url,
                    "download_urls": url_entries,
                    "done": 0,
                    "total": total,
                    "message": f"探测大小：{f.filename}",
                },
            )
        finally:
            db.close()
        sizes.append(probe_content_length(f.url) if f.url else None)

    known_total = sum(s for s in sizes if s is not None)
    unknown = any(s is None for s in sizes)
    bytes_before = 0

    for i, f in enumerate(files):
        db = SessionLocal()
        try:
            if job_cancel_requested(db, job_id):
                raise ConflictError("任务已取消")
            file_total = sizes[i]
            _touch_preset_job(
                db,
                job_id,
                progress=(i / total) if total else 0.0,
                result={
                    "mode": mode,
                    "slug": slug,
                    "phase": "download",
                    "current": f.filename,
                    "current_url": f.url,
                    "download_urls": url_entries,
                    "done": i,
                    "total": total,
                    "file_downloaded_bytes": 0,
                    "file_total_bytes": file_total,
                    "bytes_downloaded": bytes_before,
                    "bytes_total": None if unknown else known_total,
                    "bytes_downloaded_label": format_bytes(bytes_before),
                    "bytes_total_label": (
                        None if unknown else format_bytes(known_total)
                    ),
                    "message": (
                        f"下载 {f.filename}"
                        + (
                            f"（{format_bytes(0)} / {format_bytes(file_total)}）"
                            if file_total is not None
                            else ""
                        )
                    ),
                },
            )
        finally:
            db.close()

        # 本文件速度：短窗口瞬时 + 全程平均兜底
        speed_state: dict[str, float | int | None] = {
            "t0": time.monotonic(),
            "mark_t": time.monotonic(),
            "mark_bytes": 0,
            "bps": None,
        }

        def _on_progress(
            got: int,
            file_len: int | None,
            *,
            _i: int = i,
            _before: int = bytes_before,
            _fname: str = f.filename,
            _furl: str = f.url,
        ) -> None:
            now = time.monotonic()
            dt_win = now - float(speed_state["mark_t"])
            d_bytes = got - int(speed_state["mark_bytes"])
            if dt_win >= 0.35 and d_bytes >= 0:
                speed_state["bps"] = d_bytes / dt_win
                speed_state["mark_t"] = now
                speed_state["mark_bytes"] = got
            bps = speed_state["bps"]
            if bps is None:
                elapsed = max(1e-3, now - float(speed_state["t0"]))
                bps = got / elapsed if got > 0 else None
            speed_label = format_speed(float(bps) if bps is not None else None)

            file_total_b = sizes[_i] if sizes[_i] is not None else file_len
            if file_total_b and file_total_b > 0:
                frac = min(1.0, got / float(file_total_b))
            else:
                frac = 0.0
            overall = ((_i + frac) / total) if total else 0.0
            overall_got = _before + got
            if not unknown and known_total > 0:
                overall = min(0.99, overall_got / float(known_total))
            size_part = (
                f"{format_bytes(got)} / {format_bytes(file_total_b)}"
                if file_total_b is not None
                else f"{format_bytes(got)}（总大小未知）"
            )
            dbp = SessionLocal()
            try:
                if job_cancel_requested(dbp, job_id):
                    raise ConflictError("任务已取消")
                _touch_preset_job(
                    dbp,
                    job_id,
                    progress=overall,
                    result={
                        "mode": mode,
                        "slug": slug,
                        "phase": "download",
                        "current": _fname,
                        "current_url": _furl,
                        "download_urls": url_entries,
                        "done": _i,
                        "total": total,
                        "file_downloaded_bytes": got,
                        "file_total_bytes": file_total_b,
                        "bytes_downloaded": overall_got,
                        "bytes_total": None if unknown else known_total,
                        "bytes_downloaded_label": format_bytes(overall_got),
                        "bytes_total_label": (
                            None if unknown else format_bytes(known_total)
                        ),
                        "speed_bps": bps,
                        "speed_label": speed_label,
                        "message": f"{_fname}：{size_part} · {speed_label}",
                    },
                )
            finally:
                dbp.close()

        resolve_weight(f.filename, f.url, on_progress=_on_progress)
        # 完成后累加本文件字节
        done_path = weights_dir() / f.filename
        got_size = (
            done_path.stat().st_size
            if done_path.is_file()
            else (sizes[i] or 0)
        )
        if sizes[i] is None:
            sizes[i] = got_size
            known_total = sum(s for s in sizes if s is not None)
            unknown = any(s is None for s in sizes)
        bytes_before += got_size
        downloaded.append(f.filename)
    return downloaded


def run_assist_preset_job(job_id: UUID, payload: dict[str, Any]) -> dict[str, Any]:
    """后台任务：下载官方预设 / 目录项权重；mode=install 时再登记目录。

    长 IO 不持有 Depends 会话；进度按文件更新；文件之间检查取消。
    """
    mode = str(payload.get("mode") or "download").strip()
    actor_id = str(payload.get("actor_id") or "").strip()

    if mode == "catalog_download":
        mid_raw = payload.get("assist_model_id")
        if not mid_raw:
            raise ValidationAppError("catalog_download 缺少 assist_model_id")
        mid = UUID(str(mid_raw))
        db = SessionLocal()
        try:
            row = db.get(AssistModel, mid)
            if row is None:
                raise NotFoundError("辅助模型不存在")
            display = row.display_name
            slug = row.slug
            targets = catalog_model_download_targets(row)
            use_blob = not targets and bool(row.storage_backend and row.storage_key)
            # 拷贝字段后关闭会话再做 IO
            blob_backend = row.storage_backend
            blob_key = row.storage_key
            blob_kind = row.kind
            row_id = row.id
        finally:
            db.close()

        downloaded: list[str]
        if targets:
            downloaded = _download_file_list(
                job_id, mode=mode, slug=slug, files=targets
            )
        elif use_blob and blob_backend and blob_key:
            db = SessionLocal()
            try:
                if job_cancel_requested(db, job_id):
                    raise ConflictError("任务已取消")
                _touch_preset_job(
                    db,
                    job_id,
                    progress=0.1,
                    result={
                        "mode": mode,
                        "slug": slug,
                        "phase": "blob",
                        "assist_model_id": str(row_id),
                    },
                )
            finally:
                db.close()
            downloaded = _materialize_blob_weights(
                catalog_id=row_id,
                storage_backend=blob_backend,
                storage_key=blob_key,
                kind=blob_kind,
            )
        else:
            raise ValidationAppError("该目录项没有可下载的权重地址或存储定位")

        return {
            "mode": mode,
            "slug": slug,
            "downloaded": downloaded,
            "download_urls": _download_url_entries(targets) if targets else [],
            "files_ready": True,
            "assist_model_id": str(mid),
            "display_name": display,
        }

    slug = str(payload.get("slug") or "").strip()
    if mode not in ("install", "download"):
        raise ValidationAppError("mode 须为 install、download 或 catalog_download")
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

    downloaded = _download_file_list(
        job_id, mode=mode, slug=preset.slug, files=direct
    )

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
                    "download_urls": _download_url_entries(direct),
                    "total": len(direct),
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
        "download_urls": _download_url_entries(direct),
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
        existing.xal_type = preset.xal_type or None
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
            xal_type=preset.xal_type or None,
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
