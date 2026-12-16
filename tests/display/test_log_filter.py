"""LogFilter and LogFollow — the log's Display-local view state."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.renderers.imgui.log_filter import LogFilter
from punt_lux.display.renderers.imgui.log_follow import LogFollow
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model.elements.log_line import LogLine
from punt_lux.wire.model.elements.log_lines import LogLines

if TYPE_CHECKING:
    import pytest

_LINES = LogLines(
    (
        LogLine(text="Server started", level="info"),
        LogLine(text="slow query", level="warning"),
        LogLine(text="Connection refused", level="error"),
        LogLine(text="cache miss", level="debug"),
    )
)


def test_no_filter_shows_every_line_without_scanning() -> None:
    assert list(LogFilter(WidgetState(), "log").visible(_LINES)) == [0, 1, 2, 3]


def test_text_filter_ignores_case() -> None:
    log_filter = LogFilter(WidgetState(), "log")
    log_filter.set_text("CONNECTION")
    assert list(log_filter.visible(_LINES)) == [2]


def test_minimum_level_hides_quieter_lines() -> None:
    log_filter = LogFilter(WidgetState(), "log")
    log_filter.set_min_rank(2)  # warning and above
    assert list(log_filter.visible(_LINES)) == [1, 2]


def test_text_and_level_combine() -> None:
    log_filter = LogFilter(WidgetState(), "log")
    log_filter.set_text("s")  # lines 0, 1, 2 contain an "s"
    log_filter.set_min_rank(2)
    assert list(log_filter.visible(_LINES)) == [1, 2]


def test_the_result_is_reused_until_the_lines_or_filter_change() -> None:
    log_filter = LogFilter(WidgetState(), "log")
    log_filter.set_text("s")
    first = log_filter.visible(_LINES)
    assert log_filter.visible(_LINES) is first
    assert log_filter.visible(_LINES.appended(LogLines())) is not first
    log_filter.set_text("c")
    assert log_filter.visible(_LINES) is not first


def test_filters_of_two_logs_do_not_mix() -> None:
    state = WidgetState()
    LogFilter(state, "a").set_text("zzz")
    assert list(LogFilter(state, "b").visible(_LINES)) == [0, 1, 2, 3]


def test_the_filter_survives_in_the_widget_snapshot_but_the_cache_does_not() -> None:
    state = WidgetState()
    log_filter = LogFilter(state, "log")
    log_filter.set_text("s")
    log_filter.visible(_LINES)
    assert state.observable_snapshot() == {"log:log_filter": "s"}


def test_discarding_an_element_clears_its_log_state() -> None:
    state = WidgetState()
    log_filter = LogFilter(state, "log")
    log_filter.set_text("s")
    log_filter.set_min_rank(2)
    log_filter.visible(_LINES)
    LogFollow(state, "log").is_pinned(0.0, 0.0)
    state.discard_for("log")
    assert state.observable_snapshot() == {}


def test_a_view_at_the_bottom_is_pinned() -> None:
    assert LogFollow(WidgetState(), "log").is_pinned(500.0, 500.0) is True


def test_a_fresh_view_is_pinned() -> None:
    assert LogFollow(WidgetState(), "log").is_pinned(0.0, 0.0) is True


def test_a_view_scrolled_up_is_not_pinned() -> None:
    assert LogFollow(WidgetState(), "log").is_pinned(100.0, 500.0) is False


def test_pinned_state_is_observable() -> None:
    state = WidgetState()
    LogFollow(state, "log").is_pinned(100.0, 500.0)
    assert state.observable_snapshot() == {"log:log_stick": False}


def _growing(old: LogLines, more: list[LogLine], keep: int) -> LogLines:
    """Return ``old`` grown by ``more`` and trimmed to ``keep`` newest lines."""
    return old.appended(LogLines(tuple(more))).newest(keep)


def test_an_append_filters_only_the_new_lines(monkeypatch: pytest.MonkeyPatch) -> None:
    log_filter = LogFilter(WidgetState(), "log")
    log_filter.set_min_rank(2)
    base = LogLines(tuple(LogLine(text=f"l{i}", level="error") for i in range(100)))
    assert list(log_filter.visible(base)) == list(range(100))
    seen: list[str] = []
    real = vars(LogLine)["rank"].fget

    def counting(self: LogLine) -> int:
        seen.append(self.text)
        return int(real(self))

    monkeypatch.setattr(LogLine, "rank", property(counting))
    grown = _growing(base, [LogLine(text="new", level="error")] * 3, keep=1000)
    assert list(log_filter.visible(grown)) == list(range(103))
    assert seen == ["new", "new", "new"]


def test_trimming_the_front_shifts_the_cached_indices() -> None:
    log_filter = LogFilter(WidgetState(), "log")
    log_filter.set_text("keep")
    base = LogLines(
        tuple(LogLine(text="keep" if i % 2 == 0 else "no") for i in range(10))
    )
    assert list(log_filter.visible(base)) == [0, 2, 4, 6, 8]
    grown = _growing(base, [LogLine(text="keep"), LogLine(text="no")], keep=10)
    # Two lines dropped from the front: old 2, 4, 6, 8 become 0, 2, 4, 6.
    assert list(log_filter.visible(grown)) == [0, 2, 4, 6, 8]
    assert [grown[i].text for i in log_filter.visible(grown)] == ["keep"] * 5


def test_an_unrelated_replacement_is_filtered_from_scratch() -> None:
    log_filter = LogFilter(WidgetState(), "log")
    log_filter.set_text("x")
    log_filter.visible(LogLines((LogLine(text="x1"), LogLine(text="y"))))
    other = LogLines((LogLine(text="y"), LogLine(text="x2")))
    assert list(log_filter.visible(other)) == [1]
