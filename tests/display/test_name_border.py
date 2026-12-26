"""A long name in a tile border loses its host and owner before its last part."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

import pytest

from punt_lux.display.theme.elided_name import ElidedName

_CHAR = 7.0


class _Imgui:
    def calc_text_size(self, text: str) -> Any:
        return SimpleNamespace(x=_CHAR * len(text), y=14.0)


def _shown(title: str, characters: int) -> str:
    room = _CHAR * characters
    name = ElidedName(cast("Any", _Imgui()), title, room)
    return name.lead + name.last


@pytest.mark.parametrize(
    ("characters", "shown"),
    [
        (40, "host :: Terminals :: vim"),
        (20, "\u2026Terminals :: vim"),
        (10, "\u2026ls :: vim"),
        (7, "vim"),
        (3, "vim"),
    ],
)
def test_the_lead_is_cut_from_the_front(characters: int, shown: str) -> None:
    assert _shown("host :: Terminals :: vim", characters) == shown


@pytest.mark.parametrize(
    ("title", "shown"),
    [
        ("host :: T :: a-very-long-name", "a-very-\u2026"),
        ("host :: T :: a-very-long-name (2)", "a-v\u2026 (2)"),
        ("a-very-long-name (12)", "a-\u2026 (12)"),
    ],
)
def test_a_last_part_too_long_keeps_its_number(title: str, shown: str) -> None:
    assert _shown(title, 8) == shown


def test_a_lead_is_never_left_as_separators_alone() -> None:
    for characters in range(3, 24):
        assert not _shown("host :: T :: vim", characters).startswith(("\u2026 ", ":"))
