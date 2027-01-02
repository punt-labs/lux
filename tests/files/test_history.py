"""Back and Forward, as a web browser does them."""

from __future__ import annotations

from punt_lux_files import History


def _walked(*paths: str) -> History:
    history = History()
    for path in paths:
        history = history.visit(path)
    return history


def test_a_new_history_goes_nowhere() -> None:
    history = History()
    assert (history.current, history.can_back, history.can_forward) == (
        "",
        False,
        False,
    )
    assert history.back() == history.forward() == history


def test_back_then_forward() -> None:
    back = _walked("a", "b", "c").back()
    assert (back.current, back.can_back, back.can_forward) == ("b", True, True)
    assert back.forward().current == "c"


def test_a_new_choice_after_back_drops_what_was_ahead() -> None:
    history = _walked("a", "b", "c").back().back().visit("d")
    assert (history.current, history.can_forward) == ("d", False)
    assert history.back().current == "a"


def test_choosing_the_open_file_again_adds_nothing() -> None:
    assert _walked("a", "b", "b") == _walked("a", "b")


def test_only_the_latest_hundred_are_kept() -> None:
    history = _walked(*map(str, range(150)))
    for _ in range(200):
        history = history.back()
    assert history.current == "50"
