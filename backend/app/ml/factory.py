"""按 id 解析 Train/Infer 执行器。"""

from __future__ import annotations

from app.core.config import get_settings
from app.core.errors import ValidationAppError
from app.ml.base import InferExecutor, TrainExecutor
from app.ml.mock_infer import MockInferExecutor
from app.ml.mock_train import MockTrainExecutor

_VALID = frozenset({"mock", "local", "external"})


def normalize_executor(raw: str | None, *, default: str) -> str:
    v = (raw or default or "mock").strip().lower()
    if v not in _VALID:
        raise ValidationAppError(f"不支持的执行器: {v}")
    return v


def default_train_executor() -> str:
    return normalize_executor(get_settings().train_executor, default="mock")


def default_infer_executor() -> str:
    return normalize_executor(get_settings().infer_executor, default="mock")


def get_train_executor(executor_id: str) -> TrainExecutor:
    eid = normalize_executor(executor_id, default="mock")
    if eid == "mock":
        return MockTrainExecutor()
    raise ValidationAppError(
        f"执行器 {eid!r} 尚未实现；当前仅支持 mock"
    )


def get_infer_executor(executor_id: str) -> InferExecutor:
    eid = normalize_executor(executor_id, default="mock")
    if eid == "mock":
        return MockInferExecutor()
    raise ValidationAppError(
        f"执行器 {eid!r} 尚未实现；当前仅支持 mock"
    )
