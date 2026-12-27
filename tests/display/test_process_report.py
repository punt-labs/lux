"""ProcessReport -- the display metadata a Hub asks the Display for."""

from __future__ import annotations

import os
from types import SimpleNamespace

import imgui_bundle
import pytest

from punt_lux.display.process_report import ProcessReport


@pytest.fixture
def report(monkeypatch: pytest.MonkeyPatch) -> dict[str, object]:
    params = SimpleNamespace(
        renderer_backend_type="OpenGL3",
        app_window_params=SimpleNamespace(
            window_geometry=SimpleNamespace(size=(1200, 800))
        ),
    )
    monkeypatch.setattr(imgui_bundle.hello_imgui, "get_runner_params", lambda: params)
    monkeypatch.setattr(imgui_bundle.hello_imgui, "frame_rate", lambda: 59.96)
    return ProcessReport().display_info()


def test_the_report_names_the_window_and_the_frame_rate(
    report: dict[str, object],
) -> None:
    assert (report["window_width"], report["window_height"], report["fps"]) == (
        1200,
        800,
        60.0,
    )


def test_the_report_names_this_process(report: dict[str, object]) -> None:
    assert report["pid"] == os.getpid()


def test_the_report_counts_the_element_kinds_the_display_draws(
    report: dict[str, object],
) -> None:
    assert isinstance(report["element_kinds"], int)
    assert report["element_kinds"] > 0
