"""一文件一表，且表/字段注释写明主键、索引、关系。"""

from __future__ import annotations

import ast
from pathlib import Path

import app.models  # noqa: F401
from app.db.base import Base

_MODELS = Path(__file__).resolve().parents[1] / "app" / "models"


def test_one_mapped_class_per_file() -> None:
    offenders: list[str] = []
    for path in sorted(_MODELS.glob("*.py")):
        if path.name == "__init__.py":
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        mapped = [
            node.name
            for node in tree.body
            if isinstance(node, ast.ClassDef)
            and any(
                isinstance(stmt, ast.Assign)
                and any(
                    isinstance(target, ast.Name) and target.id == "__tablename__"
                    for target in stmt.targets
                )
                for stmt in node.body
            )
        ]
        if len(mapped) != 1:
            offenders.append(f"{path.name}: {mapped}")
    assert offenders == []


def test_table_and_column_comments() -> None:
    missing: list[str] = []
    for table in Base.metadata.tables.values():
        comment = table.comment or ""
        for key in ("主键", "索引", "关系"):
            if key not in comment:
                missing.append(f"{table.name} 表注释缺少「{key}」")
        for col in table.columns:
            if not col.comment:
                missing.append(f"{table.name}.{col.name} 无字段注释")
    assert missing == []
