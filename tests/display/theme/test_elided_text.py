"""ElidedText fits text to a pixel width and marks a cut with an ellipsis."""

from __future__ import annotations

from types import SimpleNamespace
from typing import Any, cast

from punt_lux.display.theme.elided_text import ElidedText


class _Imgui:
    def calc_text_size(self, text: str) -> Any:
        return SimpleNamespace(x=7.0 * len(text), y=14.0)


def _shown(text: str, width: float) -> str:
    return ElidedText(cast("Any", _Imgui()), text, width).shown


def test_text_that_fits_is_kept_whole() -> None:
    assert _shown("Build log", 70.0) == "Build log"


def test_text_that_is_too_wide_is_cut_and_ends_in_an_ellipsis() -> None:
    shown = _shown("pl-2402-keys :: Open issues", 70.0)
    assert shown == "pl-2402-k\u2026"
    assert 7.0 * len(shown) <= 70.0


def test_the_cut_text_is_the_head_of_the_original() -> None:
    title = "pl-2402-keys :: Open issues for the whole release"
    shown = _shown(title, 120.0)
    assert title.startswith(shown.removesuffix("\u2026"))


def test_no_room_leaves_only_the_ellipsis() -> None:
    assert _shown("Build log", 3.0) == "\u2026"


def test_empty_text_fits() -> None:
    assert _shown("", 0.0) == ""
