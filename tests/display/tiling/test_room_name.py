"""RoomName: trimmed, and no longer than the limit."""

from __future__ import annotations

import pytest

from punt_lux.display.tiling.room_name import RoomName


@pytest.mark.parametrize(
    ("typed", "kept"),
    [
        ("  Deploys  ", "Deploys"),
        ("   ", ""),
        ("x" * 30, "x" * 24),
        ("é🚀" * 20, "é🚀" * 12),
        ("abcdefghijklmnopqrstuvw xyz", "abcdefghijklmnopqrstuvw"),
    ],
)
def test_a_name_is_trimmed_and_cut(typed: str, kept: str) -> None:
    assert RoomName(typed).text == kept


def test_an_empty_name_is_false() -> None:
    assert not RoomName()
