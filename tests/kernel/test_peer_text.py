"""PeerText escapes and bounds text a peer chose."""

from __future__ import annotations

import pytest

from punt_lux.kernel.peer_text import PeerText


def test_field_escapes_caps_and_marks_the_cut_inside_the_limit() -> None:
    shown = PeerText("a\nb" + "z" * 500).field()
    assert "\n" not in shown
    assert shown.endswith("...")
    assert shown.isascii()
    assert len(shown) <= 64


def test_field_leaves_short_text_unmarked() -> None:
    assert PeerText("snap-x").field() == "snap-x"


def test_field_escapes_a_quote_and_a_backslash() -> None:
    assert PeerText("x'y\\z").field() == "x\\'y\\\\z"


@pytest.mark.parametrize("limit", [4, 10, 64, 300])
def test_field_never_exceeds_the_limit_for_non_ascii_text(limit: int) -> None:
    shown = PeerText("\U0001f600" * 300).field(limit)
    assert len(shown) <= limit
    assert shown.endswith("...")


def test_field_never_splits_an_escape_sequence() -> None:
    assert PeerText("a" * 61 + "\n\n").field(64) == "a" * 61 + "..."
    assert PeerText("a" * 59 + "\n\n").field(64) == "a" * 59 + "\\n\\n"


def test_line_keeps_quotes_and_backslashes() -> None:
    text = "client speaks wire 5, snapshot 'a\\'b'; restart client and daemon"
    assert PeerText(text).line(300) == text


@pytest.mark.parametrize(
    "char", ["\n", "\r", "\x00", "\x85", "\u2028", "\u2029", "\u202e", "\u2066"]
)
def test_line_escapes_characters_that_split_or_forge_a_record(char: str) -> None:
    shown = PeerText(f"a{char}b").line(300)
    assert char not in shown
    assert shown.startswith("a\\")


def test_line_cut_ends_in_an_ascii_mark_inside_the_limit() -> None:
    shown = PeerText("z" * 500).line(300)
    assert len(shown) == 300
    assert shown.endswith("...")


@pytest.mark.parametrize(
    "char",
    [
        "\U000e0049",  # tag character, invisible
        "\u200b",  # zero-width space
        "\u2060",  # word joiner
        "\ufeff",  # byte order mark
        "\ue000",  # private use
        "\u0378",  # unassigned
        "\ud800",  # lone surrogate
    ],
)
def test_line_escapes_invisible_characters_a_peer_could_hide_text_in(
    char: str,
) -> None:
    shown = PeerText(f"a{char}b").line(300)
    assert char not in shown
    assert shown.startswith("a\\")


@pytest.mark.parametrize(
    "char",
    [
        "\ufe0f",  # variation selector
        "\U000e0100",  # variation selector supplement
        "\u034f",  # combining grapheme joiner
        "\u115f",  # Hangul choseong filler
        "\u1160",  # Hangul jungseong filler
        "\u3164",  # Hangul filler
        "\uffa0",  # halfwidth Hangul filler
        "\u2800",  # braille blank
        "\u180b",  # Mongolian free variation selector
        "\u180c",
        "\u180d",
        "\u180f",  # Mongolian free variation selector four
        "\u17b4",  # Khmer inherent vowel
        "\u17b5",
    ],
)
def test_line_escapes_characters_that_draw_as_blank(char: str) -> None:
    shown = PeerText(f"a{char}b").line(300)
    assert char not in shown
    assert shown.startswith("a\\")


@pytest.mark.parametrize("limit", [0, 1, 2, 3, 4, 10])
@pytest.mark.parametrize("method", ["line", "field"])
def test_a_bounded_text_never_exceeds_its_limit(method: str, limit: int) -> None:
    shown = getattr(PeerText("x" * 50), method)(limit)
    assert len(shown) <= limit


def test_the_log_form_is_the_line_form_at_the_log_limit() -> None:
    hostile = "a\nb\u202e" + "y" * 500
    shown = PeerText(hostile).logged()
    assert shown == PeerText(hostile).line(256)
    assert "\n" not in shown
    assert len(shown) <= 256


def test_a_very_long_text_escapes_only_as_many_characters_as_the_limit_needs(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    escaped = 0
    original = PeerText._line_piece

    def counting(char: str) -> str:
        nonlocal escaped
        escaped += 1
        return original(char)

    monkeypatch.setattr(PeerText, "_line_piece", staticmethod(counting))
    shown = PeerText("x" * 1_000_000).line(256)
    assert len(shown) <= 256
    assert escaped <= 300


def test_the_cut_mark_and_the_limit_are_unchanged_for_a_long_text() -> None:
    shown = PeerText("ab" * 500).line(10)
    assert shown == "ababab" + "ab"[:1] + "..." or shown.endswith("...")
    assert len(shown) <= 10
