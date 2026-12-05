"""Which characters hide, draw as blank, or leave a text showing as nothing."""

from __future__ import annotations

import pytest

from punt_lux.kernel.visibility import Visibility


@pytest.mark.parametrize("char", ["\n", "\u200b", "\u202e", "\U000e0049", "\ue000"])
def test_controls_and_format_characters_are_hidden(char: str) -> None:
    assert Visibility.hides(char)
    assert Visibility.has_hidden_category(f"a{char}b")


@pytest.mark.parametrize("char", ["\u3164", "\u2800", "\ufe0f", "\u180f", "\u17b4"])
def test_blank_drawing_characters_are_hidden_but_not_a_hidden_category(
    char: str,
) -> None:
    assert Visibility.hides(char)
    assert not Visibility.has_hidden_category(char)


@pytest.mark.parametrize("text", ["a", "Büro ☕", "my name", "x\u00a0y"])
def test_ordinary_text_is_visible(text: str) -> None:
    assert not Visibility.hides(text[0])
    assert not Visibility.shows_as_blank(text)


@pytest.mark.parametrize(
    "text",
    ["\u3164", "\u2800", "\u115f\u1160", "\u3000\u3000", "\u00a0", " ", "a\u3164b"],
)
def test_text_that_draws_nothing_shows_as_blank(text: str) -> None:
    assert Visibility.shows_as_blank(text)


def test_an_empty_text_is_not_blank() -> None:
    assert not Visibility.shows_as_blank("")
