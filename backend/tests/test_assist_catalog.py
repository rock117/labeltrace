"""辅助模型目录解析：modelId → 默认 → ENV。"""

from __future__ import annotations

from pathlib import Path
from uuid import uuid4

import pytest
from sqlalchemy.orm import Session

from app.core.errors import ValidationAppError
from app.db.session import SessionLocal
from app.db.soft_delete import mark_deleted
from app.models.assist_model import AssistModel
from app.services.assist_catalog import resolve_assist_weight


def _db() -> Session:
    return SessionLocal()


def _touch(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x" * 32)
    return path


def _soft_delete(db: Session, row: AssistModel | None) -> None:
    if row is None:
        return
    mark_deleted(row, "pytest")
    row.is_default = False
    row.enabled = False
    db.commit()


def test_resolve_explicit_model_id(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    wt = _touch(tmp_path / "a.pt")
    db = _db()
    row: AssistModel | None = None
    try:
        row = AssistModel(
            id=uuid4(),
            slug=f"det-{uuid4().hex[:8]}",
            display_name="Det A",
            kind="detect",
            weight_path=str(wt),
            source="upload",
            enabled=True,
            is_default=False,
        )
        db.add(row)
        db.commit()
        resolved = resolve_assist_weight(db, kind="detect", model_id=str(row.id))
        assert resolved.catalog_id == str(row.id)
        assert resolved.model_id == str(row.id)
        assert resolved.detect_path == wt.resolve()
    finally:
        try:
            _soft_delete(db, row)
        except Exception:
            db.rollback()
        db.close()
        get_settings.cache_clear()


def test_resolve_kind_default(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings
    from sqlalchemy import update

    get_settings.cache_clear()
    wt = _touch(tmp_path / "default.onnx")
    db = _db()
    row: AssistModel | None = None
    try:
        db.execute(
            update(AssistModel)
            .where(AssistModel.kind == "detect")
            .values(is_default=False)
        )
        row = AssistModel(
            id=uuid4(),
            slug=f"def-{uuid4().hex[:8]}",
            display_name="Default Det",
            kind="detect",
            weight_path=str(wt),
            source="upload",
            enabled=True,
            is_default=True,
        )
        db.add(row)
        db.commit()
        resolved = resolve_assist_weight(db, kind="detect", model_id=None)
        assert resolved.catalog_id == str(row.id)
        assert resolved.detect_path == wt.resolve()
    finally:
        try:
            _soft_delete(db, row)
        except Exception:
            db.rollback()
        db.close()
        get_settings.cache_clear()


def test_resolve_env_fallback(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    monkeypatch.setenv("ASSIST_DETECT_MODEL_ID", "envyolo")
    monkeypatch.setenv("ASSIST_DETECT_WEIGHT_PATH", "")
    monkeypatch.setenv("ASSIST_DETECT_MODEL_URL", "")
    from app.core.config import get_settings
    from sqlalchemy import update

    get_settings.cache_clear()
    wt = _touch(tmp_path / "envyolo.pt")
    db = _db()
    try:
        # 仅清默认标记，避免误伤开发库里用户已启用的目录项
        db.execute(
            update(AssistModel)
            .where(AssistModel.kind == "detect")
            .values(is_default=False)
        )
        db.commit()
        resolved = resolve_assist_weight(db, kind="detect", model_id=None)
        assert resolved.catalog_id is None
        assert resolved.model_id == "envyolo"
        assert resolved.detect_path == wt.resolve()
    finally:
        db.close()
        get_settings.cache_clear()


def test_resolve_invalid_id_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    db = _db()
    try:
        with pytest.raises(ValidationAppError):
            resolve_assist_weight(db, kind="detect", model_id="not-a-uuid")
        with pytest.raises(ValidationAppError):
            resolve_assist_weight(db, kind="detect", model_id=str(uuid4()))
    finally:
        db.close()
        get_settings.cache_clear()


def test_resolve_disabled_id_raises(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ASSIST_WEIGHTS_DIR", str(tmp_path))
    from app.core.config import get_settings

    get_settings.cache_clear()
    wt = _touch(tmp_path / "off.pt")
    db = _db()
    row: AssistModel | None = None
    try:
        row = AssistModel(
            id=uuid4(),
            slug=f"off-{uuid4().hex[:8]}",
            display_name="Off",
            kind="detect",
            weight_path=str(wt),
            source="upload",
            enabled=False,
            is_default=False,
        )
        db.add(row)
        db.commit()
        with pytest.raises(ValidationAppError):
            resolve_assist_weight(db, kind="detect", model_id=str(row.id))
    finally:
        try:
            _soft_delete(db, row)
        except Exception:
            db.rollback()
        db.close()
        get_settings.cache_clear()
