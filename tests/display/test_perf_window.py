"""PerfWindow -- opens on request, reads once a second, and never unbalances ImGui."""

from __future__ import annotations

import dataclasses
from types import SimpleNamespace
from typing import Any

import pytest

from punt_lux.display.frame_window import FrameSummary
from punt_lux.display.perf_series import FpsSeries
from punt_lux.display.perf_window import PerfWindow


def _summary(frames: int = 100, fps: tuple[int, ...] = (100,)) -> FrameSummary:
    return FrameSummary(
        window_seconds=60.0,
        frames=frames,
        p50_ms=8.0,
        p95_ms=9.0,
        p99_ms=10.0,
        max_ms=11.0,
        slow_frames=0,
        fluid_threshold_ms=20.0,
        fluid_active_pct=100.0,
        below_active_pct=0.0,
        idle_window_pct=0.0,
        fps_per_second=fps,
    )


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


class _Source:
    """Counts how often the summary is read."""

    def __init__(self, summary: FrameSummary | None = None) -> None:
        self.reads = 0
        self._summary = summary or _summary()

    def __call__(self) -> FrameSummary:
        self.reads += 1
        return dataclasses.replace(self._summary, frames=self.reads)


class _Chart:
    def __init__(self, *, raises: bool = False) -> None:
        self.painted: list[FpsSeries] = []
        self._raises = raises

    def paint(self, series: FpsSeries) -> None:
        self.painted.append(series)
        if self._raises:
            msg = "chart failed"
            raise RuntimeError(msg)


class _ImGui:
    """The slice of ImGui the window uses; records text and the window stack."""

    Cond_ = SimpleNamespace(first_use_ever=SimpleNamespace(value=4))
    WindowFlags_ = SimpleNamespace(
        no_collapse=SimpleNamespace(value=32),
        always_auto_resize=SimpleNamespace(value=64),
    )

    def __init__(self, *, close_button: bool = False) -> None:
        self.depth = 0
        self.titles: list[str] = []
        self.texts: list[str] = []
        self._close_button = close_button

    def set_next_window_size(self, _size: Any, _cond: int) -> None:
        pass

    def begin(self, title: str, p_open: bool, _flags: int) -> tuple[bool, bool]:
        self.depth += 1
        self.titles.append(title)
        return True, p_open and not self._close_button

    def end(self) -> None:
        self.depth -= 1

    def text(self, value: str) -> None:
        self.texts.append(value)

    def separator(self) -> None:
        pass


def _window(
    source: _Source | None = None, chart: _Chart | None = None
) -> tuple[PerfWindow, _Source, _Chart, _Clock]:
    source = source or _Source()
    chart = chart or _Chart()
    clock = _Clock()
    window = PerfWindow(read_summary=source, chart=chart, clock=clock)
    return window, source, chart, clock


class TestOpening:
    def test_it_starts_shut(self) -> None:
        window, *_ = _window()

        assert not window.is_open

    def test_a_shut_window_reads_nothing_and_draws_nothing(self) -> None:
        window, source, chart, _ = _window()
        imgui = _ImGui()

        window.render(imgui)

        assert (source.reads, imgui.titles, chart.painted) == (0, [], [])

    def test_open_makes_it_show_with_its_title(self) -> None:
        window, *_ = _window()
        imgui = _ImGui()

        window.open()
        window.render(imgui)

        assert imgui.titles == ["Performance###performance"]

    def test_it_draws_the_readout_lines_and_the_chart(self) -> None:
        window, _, chart, _ = _window()
        imgui = _ImGui()

        window.open()
        window.render(imgui)

        assert imgui.texts[0].startswith("100 fps now")
        assert len(chart.painted) == 1

    def test_an_empty_summary_draws_one_plain_line_and_no_chart(self) -> None:
        chart = _Chart()
        window = PerfWindow(
            read_summary=lambda: _summary(frames=0, fps=()), chart=chart
        )
        imgui = _ImGui()

        window.open()
        window.render(imgui)

        assert imgui.texts == ["No frames have been recorded yet."]
        assert chart.painted == []

    def test_frames_without_a_whole_second_draw_their_lines_but_no_chart(self) -> None:
        chart = _Chart()
        window = PerfWindow(
            read_summary=lambda: _summary(frames=5, fps=()), chart=chart
        )
        imgui = _ImGui()

        window.open()
        window.render(imgui)

        assert len(imgui.texts) == 3
        assert "No frames" not in imgui.texts[0]
        assert chart.painted == []


class TestRefreshCadence:
    def test_it_reads_on_the_first_frame_open(self) -> None:
        window, source, *_ = _window()

        window.open()
        window.render(_ImGui())

        assert source.reads == 1

    def test_it_does_not_read_again_within_a_second(self) -> None:
        window, source, _, clock = _window()
        window.open()
        window.render(_ImGui())

        clock.now += 0.9
        window.render(_ImGui())

        assert source.reads == 1

    def test_it_reads_again_once_a_second_has_passed(self) -> None:
        window, source, _, clock = _window()
        window.open()
        window.render(_ImGui())

        clock.now += 1.0
        window.render(_ImGui())

        assert source.reads == 2

    def test_between_reads_it_redraws_the_held_summary(self) -> None:
        window, _, _, clock = _window()
        window.open()
        first = _ImGui()
        window.render(first)

        clock.now += 0.5
        second = _ImGui()
        window.render(second)

        assert second.texts == first.texts

    def test_reopening_after_a_close_reads_afresh(self) -> None:
        window, source, _, _ = _window()
        window.open()
        window.render(_ImGui(close_button=True))

        window.open()
        window.render(_ImGui())

        assert source.reads == 2


class TestClosing:
    def test_the_close_button_shuts_the_window(self) -> None:
        window, *_ = _window()
        window.open()

        window.render(_ImGui(close_button=True))

        assert not window.is_open

    def test_the_window_stack_stays_balanced_after_the_close_button(self) -> None:
        window, *_ = _window()
        imgui = _ImGui(close_button=True)
        window.open()

        window.render(imgui)

        assert imgui.depth == 0

    def test_the_window_stack_stays_balanced_when_the_body_raises(self) -> None:
        window, *_ = _window(chart=_Chart(raises=True))
        imgui = _ImGui()
        window.open()

        with pytest.raises(RuntimeError, match="chart failed"):
            window.render(imgui)

        assert imgui.depth == 0
