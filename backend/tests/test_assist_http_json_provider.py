"""HTTP JSON 驱动：响应归一与 registry 回退。"""

from __future__ import annotations

from app.assist.providers.base import ProviderContext
from app.assist.providers.http_json import _parse_items
from app.assist.providers.registry import get_inference_provider
from app.assist.providers.http_json import HttpJsonAssistProvider


def test_parse_items_rect_polygon_empty() -> None:
    props = _parse_items(
        {
            "items": [
                {
                    "type": "rect",
                    "bbox": [1, 2, 3, 4],
                    "score": 0.9,
                    "labelHint": "a",
                },
                {
                    "type": "polygon",
                    "points": [[0, 0], [1, 0], [1, 1]],
                    "score": 0.5,
                    "labelHint": "b",
                },
            ]
        }
    )
    assert len(props) == 2
    assert props[0].type == "rect"
    assert props[0].bbox == [1.0, 2.0, 3.0, 4.0]
    assert props[1].type == "polygon"
    assert _parse_items({"items": []}) == []


def test_registry_http_json_by_base_url() -> None:
    ctx = ProviderContext(
        provider_id="acme_detect",
        kind="detect",
        model_id="m1",
        display_name="Acme",
        options={"base_url": "https://example.test", "timeout_s": 5},
    )
    p = get_inference_provider(ctx)
    assert isinstance(p, HttpJsonAssistProvider)
    assert p.provider_id == "acme_detect"
