"""辅助模型目录：解析 modelId → 启用项 → kind 默认；目录空则明确报错。"""

from __future__ import annotations

from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Literal
from uuid import UUID

from sqlalchemy import select, update
from sqlalchemy.orm import Session

from app.assist.weights import resolve_weight, weights_dir
from app.core.errors import ValidationAppError
from app.core.logging import get_logger
from app.models.assist_model import AssistModel

logger = get_logger("labeltrace.assist.catalog")

AssistKind = Literal["detect", "segment"]
KINDS = frozenset({"detect", "segment"})

# assist_models.source 合法枚举（与模型字段 comment / 指南一致；已废弃 path）
# - upload：后台上传权重
# - ml_model：从项目模型库引入
# - preset：官方预设安装
# - remote：远程 HTTP（任意可达服务的 base_url；provider ≠ local）
# - external_runner：外部 Runner（配置 python 起 assist_ext sidecar；推理仍经 base_url）
AssistModelSource = Literal[
    "upload", "ml_model", "preset", "remote", "external_runner"
]
ASSIST_MODEL_SOURCES = frozenset(
    {"upload", "ml_model", "preset", "remote", "external_runner"}
)
# 标注台 / 后台目录可见 = 全部合法 source；推理只认目录启用项
CATALOG_SOURCES = ASSIST_MODEL_SOURCES


@dataclass(frozen=True)
class ResolvedAssistWeight:
    """解析后的推理端点（必须来自后台目录启用项）。"""

    catalog_id: str | None
    """目录 UUID 字符串。"""
    model_id: str
    """写入建议/日志的标识（目录 id）。"""
    kind: AssistKind
    display_name: str
    # detect: 单个权重文件；segment: encoder + decoder（local）
    detect_path: Path | None = None
    encoder_path: Path | None = None
    decoder_path: Path | None = None
    xal_type: str | None = None
    """官方预设类型提示；upload 可空，ONNX 可按张量形状推断。"""
    provider: str = "local"
    """推理集成身份；默认 local。"""
    provider_options: dict[str, Any] = field(default_factory=dict)
    """远程等配置；只读使用。"""


def _as_kind(raw: str) -> AssistKind:
    if raw not in KINDS:
        raise ValidationAppError("kind 须为 detect 或 segment")
    return raw  # type: ignore[return-value]


def clear_other_defaults(db: Session, kind: str, keep_id: UUID | None) -> None:
    """同 kind 仅保留 keep_id 为默认（同事务）。"""
    stmt = (
        update(AssistModel)
        .where(AssistModel.kind == kind, AssistModel.is_default.is_(True))
        .values(is_default=False)
    )
    if keep_id is not None:
        stmt = stmt.where(AssistModel.id != keep_id)
    db.execute(stmt)


def get_enabled_by_id(db: Session, model_id: UUID) -> AssistModel | None:
    row = db.get(AssistModel, model_id)
    if row is None or not bool(row.enabled):
        return None
    if (row.source or "") not in CATALOG_SOURCES:
        return None
    return row


def get_kind_default(db: Session, kind: AssistKind) -> AssistModel | None:
    return db.scalar(
        select(AssistModel)
        .where(
            AssistModel.kind == kind,
            AssistModel.enabled.is_(True),
            AssistModel.is_default.is_(True),
            AssistModel.source.in_(CATALOG_SOURCES),
        )
        .order_by(AssistModel.sort_order.asc(), AssistModel.created_at.asc())
        .limit(1)
    )


def list_enabled(
    db: Session,
    *,
    kind: AssistKind | None = None,
) -> list[AssistModel]:
    q = select(AssistModel).where(
        AssistModel.enabled.is_(True),
        AssistModel.source.in_(CATALOG_SOURCES),
    )
    if kind is not None:
        q = q.where(AssistModel.kind == kind)
    q = q.order_by(
        AssistModel.kind.asc(),
        AssistModel.sort_order.asc(),
        AssistModel.created_at.asc(),
    )
    return list(db.scalars(q).all())


def _blob_local_path(backend: str, key: str, *, catalog_id: UUID, suffix: str) -> Path:
    from app.storage.factory import get_blob_store

    store = get_blob_store(backend)
    local = store.try_local_path(key)
    if local is not None and Path(local).is_file() and Path(local).stat().st_size > 0:
        return Path(local).resolve()
    # 拉到辅助缓存目录，供 Ultralytics/ORT 长期打开
    cache = weights_dir() / "catalog" / str(catalog_id)
    cache.mkdir(parents=True, exist_ok=True)
    dest = cache / f"weight{suffix}"
    if dest.is_file() and dest.stat().st_size > 0:
        return dest.resolve()
    try:
        with store.local_file(key, suffix=suffix) as src:
            dest.write_bytes(Path(src).read_bytes())
    except Exception as e:
        logger.exception(
            "assist_catalog_blob_materialize_failed catalog_id=%s key=%s",
            catalog_id,
            key,
        )
        raise ValidationAppError(f"无法读取辅助模型权重：{e}") from e
    if not dest.is_file() or dest.stat().st_size <= 0:
        raise ValidationAppError("辅助模型权重无效或为空")
    return dest.resolve()


def _resolve_detect_path(row: AssistModel) -> Path:
    if row.storage_backend and row.storage_key:
        suffix = Path(row.weight_path or row.storage_key).suffix.lower() or ".bin"
        return _blob_local_path(
            row.storage_backend,
            row.storage_key,
            catalog_id=row.id,
            suffix=suffix,
        )
    raw = (row.weight_path or "").strip()
    if not raw:
        raise ValidationAppError(f"辅助模型 {row.display_name} 未配置权重路径")
    p = Path(raw).expanduser()
    if p.is_file() and p.stat().st_size > 0:
        return p.resolve()
    # 相对 ASSIST_WEIGHTS_DIR
    return resolve_weight(raw, row.weight_url)


def _decoder_blob_key(encoder_key: str) -> str:
    """upload 约定：encoder key 旁同目录 decoder（.encoder. → .decoder. 或 sibling decoder.onnx）。"""
    if ".encoder." in encoder_key:
        return encoder_key.replace(".encoder.", ".decoder.", 1)
    if "/" in encoder_key:
        prefix, name = encoder_key.rsplit("/", 1)
        stem = Path(name).stem
        return f"{prefix}/{stem}.decoder.onnx"
    stem = Path(encoder_key).stem
    return f"{stem}.decoder.onnx"


def _resolve_segment_paths(row: AssistModel) -> tuple[Path, Path]:
    if row.storage_backend and row.storage_key:
        enc_key = row.storage_key
        dec_key = _decoder_blob_key(enc_key)
        enc = _blob_local_path(
            row.storage_backend,
            enc_key,
            catalog_id=row.id,
            suffix=".onnx",
        )
        try:
            dec = _blob_local_path(
                row.storage_backend,
                dec_key,
                catalog_id=row.id,
                suffix=".onnx",
            )
        except ValidationAppError as e:
            logger.error(
                "assist_segment_decoder_blob_missing catalog_id=%s key=%s",
                row.id,
                dec_key,
            )
            raise ValidationAppError(
                f"辅助分割模型缺少 decoder 权重（Blob key={dec_key}）"
            ) from e
        return enc, dec

    raw = (row.weight_path or "").strip()
    if not raw:
        raise ValidationAppError(f"辅助模型 {row.display_name} 未配置权重路径")
    p = Path(raw).expanduser()
    # 绝对/相对路径指向 encoder
    if p.name.endswith(".encoder.onnx") or p.suffix.lower() == ".onnx":
        enc = p if p.is_file() else weights_dir() / p.name
        if not enc.is_file():
            enc = resolve_weight(p.name, row.weight_url)
        # decoder 同目录 sibling
        if enc.name.endswith(".encoder.onnx"):
            dec_name = enc.name.replace(".encoder.onnx", ".decoder.onnx")
        else:
            stem = enc.stem
            dec_name = f"{stem}.decoder.onnx"
        dec = enc.with_name(dec_name)
        if not dec.is_file() or dec.stat().st_size <= 0:
            logger.error(
                "assist_segment_decoder_missing catalog_id=%s path=%s",
                row.id,
                dec,
            )
            raise ValidationAppError(
                f"辅助分割模型缺少 decoder：{dec}（与 encoder 同目录）"
            )
        return enc.resolve(), dec.resolve()

    # stem：如 sam2_hiera_tiny
    stem = raw
    if stem.endswith(".encoder.onnx"):
        stem = stem[: -len(".encoder.onnx")]
    enc = resolve_weight(f"{stem}.encoder.onnx", row.weight_url)
    dec = resolve_weight(f"{stem}.decoder.onnx", None)
    return enc, dec


def _provider_of(row: AssistModel) -> tuple[str, dict[str, Any]]:
    pid = (getattr(row, "provider", None) or "local").strip() or "local"
    raw = getattr(row, "provider_options", None)
    opts: dict[str, Any] = dict(raw) if isinstance(raw, dict) else {}
    return pid, opts


def _from_row(row: AssistModel) -> ResolvedAssistWeight:
    kind = _as_kind(row.kind)
    cid = str(row.id)
    xt = (row.xal_type or "").strip() or None
    provider, options = _provider_of(row)
    # 非 local：不解析本机权重文件（由远程 driver / 适配器消费 options）
    if provider != "local":
        return ResolvedAssistWeight(
            catalog_id=cid,
            model_id=cid,
            kind=kind,
            display_name=row.display_name,
            xal_type=xt,
            provider=provider,
            provider_options=options,
        )
    if kind == "detect":
        path = _resolve_detect_path(row)
        return ResolvedAssistWeight(
            catalog_id=cid,
            model_id=cid,
            kind="detect",
            display_name=row.display_name,
            detect_path=path,
            xal_type=xt,
            provider=provider,
            provider_options=options,
        )
    enc, dec = _resolve_segment_paths(row)
    return ResolvedAssistWeight(
        catalog_id=cid,
        model_id=cid,
        kind="segment",
        display_name=row.display_name,
        encoder_path=enc,
        decoder_path=dec,
        xal_type=xt,
        provider=provider,
        provider_options=options,
    )


def resolve_assist_weight(
    db: Session,
    *,
    kind: AssistKind,
    model_id: str | UUID | None = None,
) -> ResolvedAssistWeight:
    """
    解析顺序：显式 modelId（须启用且 kind 匹配）→ 该 kind 默认启用项。
    目录无可用项或无效 id：ValidationAppError（不再回退 ASSIST_* ENV）。
    """
    kind = _as_kind(kind)
    raw = str(model_id).strip() if model_id is not None else ""
    if raw:
        try:
            uid = UUID(raw)
        except ValueError as e:
            logger.warning("assist_model_id_invalid raw=%s", raw)
            raise ValidationAppError(f"无效的辅助模型 id：{raw}") from e
        row = get_enabled_by_id(db, uid)
        if row is None:
            logger.warning("assist_model_not_in_catalog id=%s", uid)
            raise ValidationAppError(
                "辅助模型不存在、未启用，或不在后台模型目录中"
            )
        if row.kind != kind:
            raise ValidationAppError(
                f"辅助模型 kind 不匹配：需要 {kind}，实际为 {row.kind}"
            )
        try:
            return _from_row(row)
        except ValidationAppError:
            logger.exception(
                "assist_catalog_weight_resolve_failed id=%s kind=%s", uid, kind
            )
            raise

    default = get_kind_default(db, kind)
    if default is not None:
        try:
            return _from_row(default)
        except ValidationAppError:
            logger.exception(
                "assist_catalog_default_weight_failed id=%s kind=%s",
                default.id,
                kind,
            )
            raise

    label = "检测" if kind == "detect" else "分割"
    logger.warning("assist_catalog_empty kind=%s", kind)
    raise ValidationAppError(
        f"后台尚未配置可用的{label}模型，请到「模型管理」添加并启用后再试"
    )
