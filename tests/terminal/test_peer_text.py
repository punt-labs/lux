"""PeerText escapes and bounds text a peer chose."""

from __future__ import annotations

from punt_lux.terminal.peer_text import PeerText


def test_clipped_escapes_caps_and_marks_the_cut() -> None:
    shown = PeerText("a\nb" + "z" * 500).clipped()
    assert "\n" not in shown
    assert shown.endswith("\u2026")
    assert len(shown) <= 64 + 1


def test_clipped_leaves_short_text_unmarked() -> None:
    assert PeerText("snap-x").clipped() == "snap-x"


def test_clipped_honours_a_longer_limit() -> None:
    assert len(PeerText("z" * 500).clipped(300)) == 301


def test_clipped_escapes_a_quote() -> None:
    assert PeerText("x'y").clipped() == "x\\'y"


def test_clipped_bounds_the_escaped_length_for_non_ascii_text() -> None:
    shown = PeerText("\U0001f600" * 300).clipped(64)
    assert len(shown) <= 64 + 1
    assert shown.endswith("\u2026")
    assert "\\U0001f600" in shown


def test_clipped_never_splits_an_escape_sequence() -> None:
    assert PeerText("a" * 63 + "\n").clipped(64) == "a" * 63 + "\u2026"
