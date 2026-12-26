"""NameText: what of someone else's text can be a terminal's name."""

from __future__ import annotations

from punt_lux.pty.name_text import NameText

_BRAILLE_BLANK = "\u2800"


def test_a_name_whose_cut_shows_as_blank_is_no_name() -> None:
    assert NameText(_BRAILLE_BLANK * 64 + "a").name == ""
