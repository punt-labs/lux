"""LogGrowth — recognising that a log's lines only grew since the last frame."""

from __future__ import annotations

from punt_lux.display.renderers.imgui.log_growth import LogGrowth
from punt_lux.wire.model.elements.log_line import LogLine
from punt_lux.wire.model.elements.log_lines import LogLines

_BASE = LogLines(tuple(LogLine(text=f"l{i}") for i in range(5)))


def _grow(count: int, keep: int) -> LogLines:
    more = LogLines(tuple(LogLine(text="n") for _ in range(count)))
    return _BASE.appended(more).newest(keep)


def test_an_append_reports_where_the_new_lines_start() -> None:
    growth = LogGrowth.between(_BASE, _grow(3, keep=100))
    assert growth is not None
    assert (growth.trimmed, growth.first_new) == (0, 5)


def test_trimming_reports_how_many_front_lines_went() -> None:
    growth = LogGrowth.between(_BASE, _grow(3, keep=6))
    assert growth is not None
    assert (growth.trimmed, growth.first_new) == (2, 3)


def test_unrelated_lines_are_not_growth() -> None:
    other = LogLines(tuple(LogLine(text=f"l{i}") for i in range(5)))
    assert LogGrowth.between(_BASE, other) is None


def test_growth_from_nothing_is_all_new() -> None:
    growth = LogGrowth.between(LogLines(), _BASE)
    assert growth is not None
    assert (growth.trimmed, growth.first_new) == (0, 0)
