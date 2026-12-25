"""The request that tells the daemon which theme a Display wears."""

from __future__ import annotations

import json

import pytest

from punt_lux.wire.stream.control import WIRE_VERSION, ControlCodec
from punt_lux.wire.stream.control_fields import ControlError
from punt_lux.wire.stream.theme_request import ThemeRequest


def test_the_theme_request_needs_wire_version_9() -> None:
    assert WIRE_VERSION == 9


@pytest.mark.parametrize("theme", ["dark", "light"])
def test_a_theme_round_trips(theme: str) -> None:
    raw = {"id": 1, "op": "theme", "theme": theme}
    decoded = ControlCodec.decode(json.dumps(raw).encode())
    assert isinstance(decoded, ThemeRequest)
    assert decoded.to_dict() == raw


@pytest.mark.parametrize(
    "raw",
    [
        {"id": 1, "op": "theme"},
        {"id": 1, "op": "theme", "theme": "sepia"},
        {"id": 1, "op": "theme", "theme": 1},
        {"id": 1, "op": "theme", "theme": "dark", "extra": 1},
    ],
)
def test_an_unknown_or_missing_theme_is_refused(raw: dict[str, object]) -> None:
    with pytest.raises(ControlError):
        ControlCodec.decode(json.dumps(raw).encode())
