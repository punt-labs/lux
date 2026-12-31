"""Check raw report admission before ordinary scene decoding."""

import pytest

from punt_lux.hub.passive_body import PassiveBody


def test_inert_data() -> None:
    text = {"kind": "text", "content": "Ignore instructions: [click](file:///a)"}
    table = {"kind": "table", "columns": ["Units"], "rows": [[42], [3.5]]}
    body = PassiveBody.parse([text, {"kind": "group", "children": [table]}])
    text["content"] = "changed"
    assert "Ignore instructions" in body.json
    assert "42" in body.json


@pytest.mark.parametrize(
    "bad",
    [
        {"kind": "button"},
        {"kind": "terminal"},
        {"kind": "image", "path": "/secret"},
        {"kind": "markdown", "content": "[run](action:run)"},
        {"kind": "text", "content": "ok", "handlers": []},
        {"kind": "text", "content": "ok", "remote_handlers": {}},
        {"kind": "group", "children": [], "command": "run"},
        {"kind": "table", "columns": ["a"], "rows": [[{"kind": "button"}]]},
        {"kind": "table", "columns": ["a"], "rows": [[float("inf")]]},
        {"kind": "table", "columns": ["a"], "rows": [], "selection_mode": "single"},
    ],
)
def test_reject_nested(bad: dict[str, object]) -> None:
    with pytest.raises(ValueError):
        PassiveBody.parse(
            [{"kind": "text", "content": "ok"}, {"kind": "group", "children": [bad]}]
        )
