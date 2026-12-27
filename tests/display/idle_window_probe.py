"""Run a real hello_imgui window idling at 1 fps and measure what wakes it.

Run as a script under Xvfb; prints one JSON line.  It answers three questions
the connection thread depends on: does ``immapp.run`` release the GIL while it
idles, does a posted empty event run a frame at once, and does it still do so
with the window withdrawn.
"""

from __future__ import annotations

import json
import shutil
import subprocess
import sys
import threading
import time
from typing import Any

import imgui_bundle
from imgui_bundle import immapp

from punt_lux.display.glfw_loader import GlfwLibrary

_WINDOW_TITLE = "lux-idle-probe"
_SETTLE_SECONDS = 2.5
_COUNTING_SECONDS = 3.0
_WAKE_TRIALS = 5
_WAKE_TIMEOUT_SECONDS = 3.0


class IdleProbe:
    """Collect frame times and a spinning counter while the window idles."""

    _frames: list[float]
    _counter: int
    _result: dict[str, Any]
    _glfw: GlfwLibrary

    def __new__(cls) -> IdleProbe:
        self = super().__new__(cls)
        self._frames = []
        self._counter = 0
        self._result = {}
        self._glfw = GlfwLibrary()
        return self

    def run(self) -> dict[str, Any]:
        """Open the window, let the poker thread measure, and return its findings."""
        params = imgui_bundle.hello_imgui.RunnerParams()
        params.app_window_params.window_title = _WINDOW_TITLE
        params.app_window_params.window_geometry.size = (200, 200)
        params.fps_idling.enable_idling = True
        params.fps_idling.fps_idle = 1.0
        params.callbacks.show_gui = self._on_frame
        params.callbacks.post_init = self._start_poker
        immapp.run(params)
        return self._result

    def _on_frame(self) -> None:
        self._frames.append(time.monotonic())

    def _start_poker(self) -> None:
        threading.Thread(target=self._spin, daemon=True).start()
        threading.Thread(target=self._measure, daemon=True).start()

    def _spin(self) -> None:
        while True:
            self._counter += 1
            time.sleep(0.005)

    def _measure(self) -> None:
        time.sleep(_SETTLE_SECONDS)
        c0, f0 = self._counter, len(self._frames)
        time.sleep(_COUNTING_SECONDS)
        c1, f1 = self._counter, len(self._frames)
        self._result["spin_per_second"] = (c1 - c0) / _COUNTING_SECONDS
        self._result["idle_frames_per_second"] = (f1 - f0) / _COUNTING_SECONDS
        self._result["visible_wake_seconds"] = self._wake_latencies()
        self._withdraw()
        time.sleep(_SETTLE_SECONDS)
        f2 = len(self._frames)
        time.sleep(_COUNTING_SECONDS)
        self._result["withdrawn_frames_per_second"] = (
            len(self._frames) - f2
        ) / _COUNTING_SECONDS
        self._result["withdrawn_wake_seconds"] = self._wake_latencies()
        imgui_bundle.hello_imgui.get_runner_params().app_shall_exit = True
        self._glfw.post_empty_event()

    def _wake_latencies(self) -> list[float]:
        """Post an empty event just after a natural frame; time the next frame."""
        latencies: list[float] = []
        for _ in range(_WAKE_TRIALS):
            self._await_frame_boundary()
            before = len(self._frames)
            posted = time.monotonic()
            self._glfw.post_empty_event()
            deadline = posted + _WAKE_TIMEOUT_SECONDS
            while len(self._frames) == before and time.monotonic() < deadline:
                time.sleep(0.001)
            woke = len(self._frames) > before
            latencies.append(self._frames[before] - posted if woke else float("inf"))
        return latencies

    def _await_frame_boundary(self) -> None:
        """Return 0.3 s after a frame, when the next natural one is 0.7 s away."""
        seen = len(self._frames)
        while len(self._frames) == seen:
            time.sleep(0.005)
        time.sleep(0.3)

    @staticmethod
    def _withdraw() -> None:
        """Unmap the window.  Xvfb has no compositor, so this approximates occlusion."""
        xdotool = shutil.which("xdotool")
        if xdotool is None:
            msg = "xdotool is required to withdraw the probe window"
            raise RuntimeError(msg)
        found = subprocess.run(
            [xdotool, "search", "--name", f"^{_WINDOW_TITLE}$"],
            capture_output=True,
            text=True,
            check=True,
        )
        for window_id in found.stdout.split():
            subprocess.run([xdotool, "windowunmap", window_id], check=True)


def main() -> None:
    """Print the measurements as one JSON line."""
    sys.stdout.write(json.dumps(IdleProbe().run()) + "\n")
    sys.stdout.flush()


if __name__ == "__main__":
    main()
