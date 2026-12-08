"""pytest 启动时强制使用独立库，避免写入开发库 labeltrace。

优先级：环境变量 TEST_DATABASE_URL → 默认 …/labeltrace_test。
本文件在收集用例前加载，并在导入 app 之前设置 DATABASE_URL。
"""

from __future__ import annotations

import os
from pathlib import Path

import pytest
from sqlalchemy import create_engine, text
from sqlalchemy.engine.url import make_url

_BACKEND_ROOT = Path(__file__).resolve().parents[1]
_DEFAULT_TEST_URL = (
    "postgresql+psycopg2://postgres:postgres@127.0.0.1:15432/labeltrace_test"
)


def _resolve_test_database_url() -> str:
    explicit = (os.environ.get("TEST_DATABASE_URL") or "").strip()
    if explicit:
        return explicit
    return _DEFAULT_TEST_URL


# 必须在任何 app.* import 之前生效（pytest 先加载 conftest）
_TEST_DB_URL = _resolve_test_database_url()
os.environ["DATABASE_URL"] = _TEST_DB_URL
# 二进制与辅助权重也与开发目录分开，避免测上传污染正式 blobs
os.environ.setdefault(
    "BLOB_LOCAL_ROOT", str(_BACKEND_ROOT / "data" / "blobs_test")
)
os.environ.setdefault(
    "ASSIST_WEIGHTS_DIR", str(_BACKEND_ROOT / "data" / "assist_weights_test")
)


def _ensure_database(url: str) -> None:
    """在同一 Postgres 实例上创建测试库（若不存在）。"""
    u = make_url(url)
    dbname = u.database
    if not dbname:
        raise RuntimeError("TEST_DATABASE_URL / DATABASE_URL 缺少库名")
    if dbname == "labeltrace":
        raise RuntimeError(
            "pytest 拒绝使用开发库名 labeltrace；请设 TEST_DATABASE_URL 为 labeltrace_test"
        )
    admin_url = u.set(database="postgres")
    engine = create_engine(
        admin_url.render_as_string(hide_password=False),
        isolation_level="AUTOCOMMIT",
        pool_pre_ping=True,
    )
    try:
        with engine.connect() as conn:
            exists = conn.execute(
                text("SELECT 1 FROM pg_database WHERE datname = :n"),
                {"n": dbname},
            ).scalar()
            if not exists:
                # 库名来自配置，非用户输入拼接点
                conn.execute(text(f'CREATE DATABASE "{dbname}"'))
    finally:
        engine.dispose()


def _alembic_upgrade() -> None:
    from alembic import command
    from alembic.config import Config

    from app.core.config import get_settings

    get_settings.cache_clear()
    cfg = Config(str(_BACKEND_ROOT / "alembic.ini"))
    # cwd 影响 alembic script 相对路径
    prev = os.getcwd()
    try:
        os.chdir(_BACKEND_ROOT)
        command.upgrade(cfg, "head")
    finally:
        os.chdir(prev)
        get_settings.cache_clear()


def pytest_configure(config: pytest.Config) -> None:
    del config  # 未使用；保留钩子签名
    _ensure_database(_TEST_DB_URL)
    _alembic_upgrade()


def pytest_report_header(config: pytest.Config) -> str:
    del config
    return f"labeltrace test DATABASE_URL={_TEST_DB_URL}"
