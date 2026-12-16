"""LogFilter — one log's Display-local filter text and minimum level."""

from __future__ import annotations

from typing import Literal

from punt_lux.display.renderers.imgui.log_filter import LogFilter
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.elements.log import LogElement
from punt_lux.wire.model.elements.log_line import LogLine
from punt_lux.wire.model.elements.log_lines import LogLines
from punt_lux.wire.model.messages import message_from_dict, message_to_dict

_LINES = LogLines(
    (
        LogLine(text="Server started", level="info"),
        LogLine(text="slow query", level="warning"),
        LogLine(text="Connection refused", level="error"),
        LogLine(text="cache miss", level="debug"),
    )
)


def test_no_filter_shows_every_line_without_scanning() -> None:
    assert list(LogFilter(WidgetState(TableStates()), "log").visible(_LINES)) == [
        0,
        1,
        2,
        3,
    ]


def test_text_filter_ignores_case() -> None:
    log_filter = LogFilter(WidgetState(TableStates()), "log")
    log_filter.set_text("CONNECTION")
    assert list(log_filter.visible(_LINES)) == [2]


def test_minimum_level_hides_quieter_lines() -> None:
    log_filter = LogFilter(WidgetState(TableStates()), "log")
    log_filter.set_min_rank(2)  # warning and above
    assert list(log_filter.visible(_LINES)) == [1, 2]


def test_text_and_level_combine() -> None:
    log_filter = LogFilter(WidgetState(TableStates()), "log")
    log_filter.set_text("s")  # lines 0, 1, 2 contain an "s"
    log_filter.set_min_rank(2)
    assert list(log_filter.visible(_LINES)) == [1, 2]


def test_the_result_is_reused_until_the_lines_or_filter_change() -> None:
    log_filter = LogFilter(WidgetState(TableStates()), "log")
    log_filter.set_text("s")
    first = log_filter.visible(_LINES)
    assert log_filter.visible(_LINES) is first
    assert log_filter.visible(_LINES.appended(LogLines())) is not first
    log_filter.set_text("c")
    assert log_filter.visible(_LINES) is not first


def test_filters_of_two_logs_do_not_mix() -> None:
    state = WidgetState(TableStates())
    LogFilter(state, "a").set_text("zzz")
    assert list(LogFilter(state, "b").visible(_LINES)) == [0, 1, 2, 3]


def test_the_filter_survives_in_the_widget_snapshot_but_the_cache_does_not() -> None:
    state = WidgetState(TableStates())
    log_filter = LogFilter(state, "log")
    log_filter.set_text("s")
    log_filter.visible(_LINES)
    assert state.observable_snapshot() == {"log:log_filter": "s"}


def test_discarding_an_element_clears_its_log_state() -> None:
    state = WidgetState(TableStates())
    log_filter = LogFilter(state, "log")
    log_filter.set_text("s")
    log_filter.set_min_rank(2)
    log_filter.visible(_LINES)
    state.discard_for("log")
    assert state.observable_snapshot() == {}


def _lines(texts: list[str], level: Literal["info", "error"] = "info") -> LogLines:
    return LogLines(tuple(LogLine(text=t, level=level) for t in texts))


def _shown(log_filter: LogFilter, lines: LogLines) -> list[str]:
    return [lines[i].text for i in log_filter.visible(lines)]


def test_a_trim_over_a_repeated_tail_hides_the_line_that_left_the_log() -> None:
    before = ["error boot"] + ["waiting"] * 12
    after = [*before[1:], "waiting"]  # max_lines drops one and appends one
    log_filter = LogFilter(WidgetState(TableStates()), "log")
    log_filter.set_text("error")
    assert _shown(log_filter, _lines(before)) == ["error boot"]
    assert _shown(log_filter, _lines(after)) == []


def test_a_trimmed_log_keeps_showing_the_error_line_it_still_holds() -> None:
    log = LogElement.from_dict(
        {
            "kind": "log",
            "id": "L",
            "max_lines": 20,
            "lines": ["ok", "err disk full", *["ok"] * 18],
        }
    )
    log_filter = LogFilter(WidgetState(TableStates()), "L")
    log_filter.set_text("err")
    assert _shown(log_filter, log.lines) == ["err disk full"]
    log.apply_patch({"append_lines": ["ok"]})
    resent = LogElement.from_dict(log.to_dict())
    assert _shown(log_filter, resent.lines) == ["err disk full"]


def test_a_level_filter_follows_the_lines_after_a_trim() -> None:
    log_filter = LogFilter(WidgetState(TableStates()), "L")
    log_filter.set_min_rank(LogLine(text="", level="error").rank)
    before = LogLines(
        (
            LogLine(text="a"),
            LogLine(text="boom", level="error"),
            *(LogLine(text="a") for _ in range(18)),
        )
    )
    assert _shown(log_filter, before) == ["boom"]
    after = before.appended(_lines(["a"])).newest(20)
    assert _shown(log_filter, after) == ["boom"]
    last = before.appended(_lines(["a", "a"])).newest(19)
    assert _shown(log_filter, last) == []  # the error line has been dropped


def test_a_replacement_with_the_same_tail_is_filtered_afresh() -> None:
    log_filter = LogFilter(WidgetState(TableStates()), "L")
    log_filter.set_text("err")
    assert _shown(log_filter, _lines(["err one", *["ok"] * 9])) == ["err one"]
    assert _shown(log_filter, _lines(["fine", *["ok"] * 9])) == []


def test_a_decoded_resend_is_filtered_afresh_and_correctly() -> None:
    def decoded(count: int) -> LogLines:
        wire = {
            "kind": "log",
            "id": "log",
            "lines": [f"line {i}" for i in range(count)],
        }
        msg = SceneMessage(id="s", elements=[LogElement.from_dict(wire)], frame_id="s")
        restored = message_from_dict(message_to_dict(msg))
        assert isinstance(restored, SceneMessage)
        elem = restored.elements[0]
        assert isinstance(elem, LogElement)
        return elem.lines

    log_filter = LogFilter(WidgetState(TableStates()), "log")
    log_filter.set_text("line 49")
    assert len(log_filter.visible(decoded(500))) == 11  # 49, 490-499
    assert len(log_filter.visible(decoded(502))) == 11


def test_the_filter_pass_at_the_largest_log_is_one_scan_of_its_lines() -> None:
    lines = LogLines(tuple(LogLine(text=f"line {i}") for i in range(50_000)))
    log_filter = LogFilter(WidgetState(TableStates()), "log")
    log_filter.set_text("line 4999")
    assert len(log_filter.visible(lines)) == 11
