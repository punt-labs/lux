"""Option is Alt on the layouts Ghostty chose, and only there."""

from __future__ import annotations

import pytest

from punt_lux.display.keys.option_key import OptionKey


@pytest.mark.parametrize(
    "layout,is_alt",
    [
        ("com.apple.keylayout.US", True),
        ("com.apple.keylayout.USInternational", True),
        ("com.apple.keylayout.USInternational-PC", False),
        ("com.apple.keylayout.ABC", False),
        ("com.apple.keylayout.British", False),
        ("com.apple.inputmethod.Kotoeri.RomajiTyping.Japanese", False),
        ("", False),
    ],
)
def test_option_is_alt_by_layout(layout: str, is_alt: bool) -> None:
    option = OptionKey()
    option.strike(layout)
    assert option.is_alt is is_alt


def test_no_layout_is_known_before_the_first_chord() -> None:
    assert not OptionKey().is_alt
