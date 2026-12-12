"""训练/推测 Provider 注册与禁名。"""

from __future__ import annotations

import pytest

from app.core.errors import ValidationAppError
from app.ml.factory import get_infer_provider, get_train_provider, normalize_provider_id
from app.ml.mock_train import MockTrainProvider
from app.ml.stubs import HttpJsonTrainProvider, LocalTrainProvider


def test_normalize_rejects_http_and_external() -> None:
    with pytest.raises(ValidationAppError):
        normalize_provider_id("http", default="mock")
    with pytest.raises(ValidationAppError):
        normalize_provider_id("external", default="mock")


def test_mock_and_local_stub() -> None:
    assert isinstance(get_train_provider("mock"), MockTrainProvider)
    assert isinstance(get_train_provider("local"), LocalTrainProvider)
    with pytest.raises(ValidationAppError, match="尚未实现"):
        get_train_provider("local").run(None)  # type: ignore[arg-type]


def test_http_json_stub_by_options() -> None:
    p = get_train_provider(
        "acme_train",
        config={"provider_options": {"driver": "http_json", "base_url": "https://x"}},
    )
    assert isinstance(p, HttpJsonTrainProvider)
    assert p.provider_id == "acme_train"
    with pytest.raises(ValidationAppError, match="尚未实现"):
        get_infer_provider(
            "acme_infer",
            config={"provider_options": {"base_url": "https://x"}},
        ).run(None, [])  # type: ignore[arg-type]
