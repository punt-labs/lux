"""A real idle hello_imgui window: the facts the connection thread stands on.

The Display's connection thread runs beside ``immapp.run`` and wakes it with
``glfwPostEmptyEvent``.  That design holds only if the native loop releases the
GIL while it idles and if a posted empty event runs a frame at once, including
with the window withdrawn.  These tests open a window under a private Xvfb (never
the operator's X display) at ``fps_idle = 1.0`` and measure.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
from pathlib import Path
from typing import ClassVar, Self

import pytest

pytestmark = [pytest.mark.e2e, pytest.mark.gui]

_PROBE = Path(__file__).with_name("idle_window_probe.py")
_WAKE_BOUND_SECONDS = 0.1


class _Measurements:
    """The probe's JSON line, parsed once per module."""

    _values: dict[str, object]
    _cached: ClassVar[Self | None] = None

    def __new__(cls, values: dict[str, object]) -> Self:
        self = super().__new__(cls)
        self._values = values
        return self

    @classmethod
    def measure(cls) -> Self:
        """Run the probe under a private Xvfb and parse what it printed."""
        if cls._cached is None:
            xvfb_run = shutil.which("xvfb-run")
            if xvfb_run is None:
                msg = "xvfb-run is required to open the idle probe window"
                raise RuntimeError(msg)
            done = subprocess.run(
                [xvfb_run, "-a", sys.executable, str(_PROBE)],
                capture_output=True,
                text=True,
                timeout=90,
                check=True,
            )
            cls._cached = cls(json.loads(done.stdout.strip().splitlines()[-1]))
        return cls._cached

    def number(self, key: str) -> float:
        """Return one measurement as a number."""
        value = self._values[key]
        assert isinstance(value, int | float)
        return float(value)

    def numbers(self, key: str) -> list[float]:
        """Return a list-valued measurement."""
        value = self._values[key]
        assert isinstance(value, list)
        return [float(item) for item in value]


class TestIdleWindow:
    def test_the_window_really_idles_at_one_frame_a_second(self) -> None:
        assert _Measurements.measure().number("idle_frames_per_second") <= 2.0

    def test_a_python_thread_keeps_running_while_the_loop_idles(self) -> None:
        """``immapp.run`` releases the GIL while it idles (assumption a)."""
        # The spinning thread sleeps 5 ms per turn: 200 turns a second if it runs.
        assert _Measurements.measure().number("spin_per_second") >= 100

    def test_a_posted_empty_event_runs_a_frame_at_once(self) -> None:
        """The wake reaches an idle loop from another thread (assumption b)."""
        latencies = _Measurements.measure().numbers("visible_wake_seconds")
        assert max(latencies) <= _WAKE_BOUND_SECONDS, latencies

    def test_a_posted_empty_event_runs_a_frame_with_the_window_withdrawn(
        self,
    ) -> None:
        """The wake reaches a withdrawn window (assumption c, Xvfb approximation)."""
        latencies = _Measurements.measure().numbers("withdrawn_wake_seconds")
        assert max(latencies) <= _WAKE_BOUND_SECONDS, latencies
