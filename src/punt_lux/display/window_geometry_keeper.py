"""Where Lux's window opens: where the user left it, else the screen-based default."""

from __future__ import annotations

import ctypes
import json
import logging
import time
from importlib import import_module
from pathlib import Path
from typing import Any, ClassVar, Self, cast, final

from punt_lux.display.default_window_size import DefaultWindowSize
from punt_lux.display.glfw_window import GlfwWindow
from punt_lux.display.monitor_work_area import MonitorWorkArea
from punt_lux.kernel.home_paths import LuxHome

logger = logging.getLogger(__name__)

type _Placement = tuple[int, int, int, int]  # x, y, width, height in screen units


@final
class WindowGeometryKeeper:
    """Restore the window's last position and size, and keep them current.

    hello_imgui writes its own geometry only on a clean exit, and a supervisor
    restart stops the Display with SIGTERM, so the keeper saves while the
    window is open: once the placement has held still for ``_SETTLE_SECONDS``.
    A saved size always wins over the default rule; a saved position is used only
    while it still lies on an attached monitor.
    """

    __slots__ = (
        "_is_tracking",
        "_monitors",
        "_path",
        "_pending",
        "_pending_since",
        "_saved",
        "_window",
    )

    _SETTLE_SECONDS: ClassVar[float] = 1.0
    _MIN_SIZE: ClassVar[tuple[int, int]] = (400, 300)
    _NOTHING: ClassVar[_Placement] = (0, 0, 0, 0)

    _is_tracking: bool
    _path: Path
    _monitors: tuple[MonitorWorkArea, ...]
    _saved: _Placement
    _pending: _Placement
    _pending_since: float
    # None until the first frame: the native window does not exist before then.
    _window: GlfwWindow | None

    def __new__(cls, path: Path, monitors: tuple[MonitorWorkArea, ...]) -> Self:
        self = super().__new__(cls)
        self._window = None
        self._is_tracking = True
        self._path = path
        self._monitors = monitors
        self._saved = self._read(path)
        self._pending = self._saved
        self._pending_since = 0.0
        return self

    @classmethod
    def at_home(cls) -> Self:
        """Return the keeper over the user's saved window and attached monitors."""
        return cls(
            LuxHome.resolve().root / "window.json", MonitorWorkArea.all_monitors()
        )

    def configure(self, params: Any) -> None:  # hello_imgui has no type stubs
        """Set the runner's window geometry and start keeping it current."""
        hello_imgui = import_module("imgui_bundle.hello_imgui")

        geometry = params.app_window_params.window_geometry
        geometry.window_size_measure_mode = (
            hello_imgui.WindowSizeMeasureMode.screen_coords
        )
        geometry.size = DefaultWindowSize.on_primary_monitor().size()
        geometry.position_mode = hello_imgui.WindowPositionMode.monitor_center
        self._restore(geometry, hello_imgui)
        params.callbacks.post_new_frame = self.remember_frame

    def _restore(self, geometry: Any, hello_imgui: Any) -> None:
        """Apply the saved placement, limited to the screen it would open on."""
        x, y, width, height = self._saved
        if min(width - self._MIN_SIZE[0], height - self._MIN_SIZE[1]) < 0:
            return
        holder = self._holder(x, y)
        geometry.size = self._fit(width, height, holder or MonitorWorkArea.primary())
        if holder is None:
            logger.info("saved window position %d,%d is off every screen", x, y)
            return
        geometry.position = holder.inside(x, y, *geometry.size)
        geometry.position_mode = hello_imgui.WindowPositionMode.from_coords

    def _holder(self, x: int, y: int) -> MonitorWorkArea | None:
        """Return the attached monitor holding the screen point, if any."""
        return next((m for m in self._monitors if m.contains(x, y)), None)

    @staticmethod
    def _fit(width: int, height: int, area: MonitorWorkArea) -> tuple[int, int]:
        """Return the saved size limited to ``area``, logging when it changes."""
        size = area.capped(width, height)
        if size != (width, height):
            logger.info(
                "saved window size %dx%d capped to %dx%d to fit its screen",
                width,
                height,
                *size,
            )
        return size

    def remember_frame(self) -> None:
        """Save the window's placement once it has stopped changing.

        Runs on every frame, so a failure to read the window is logged once and
        ends tracking for the session instead of raising into the render loop.
        """
        if not self._is_tracking:
            return
        try:
            placement = self._live_window().placement()
        except (OSError, ctypes.ArgumentError):
            self._is_tracking = False
            logger.warning("window position will not be remembered", exc_info=True)
            return
        self._settle(placement)

    def _live_window(self) -> GlfwWindow:
        if self._window is None:
            hello_imgui = import_module("imgui_bundle.hello_imgui")
            self._window = GlfwWindow(
                cast("int", hello_imgui.get_glfw_window_address())
            )
        return self._window

    def _settle(self, placement: _Placement) -> None:
        if placement == self._saved:
            self._pending = placement
            return
        now = time.monotonic()
        if placement != self._pending:
            self._pending = placement
            self._pending_since = now
        elif now - self._pending_since >= self._SETTLE_SECONDS:
            self._write(placement)

    def _write(self, placement: _Placement) -> None:
        self._saved = placement  # even on failure, so a bad disk is tried once
        x, y, width, height = placement
        text = json.dumps({"x": x, "y": y, "width": width, "height": height})
        try:
            self._path.parent.mkdir(parents=True, exist_ok=True, mode=0o700)
            temporary = self._path.with_name(f"{self._path.name}.tmp")
            temporary.write_text(text)
            temporary.replace(self._path)
        except OSError:
            logger.warning("could not save window geometry", exc_info=True)

    @classmethod
    def _read(cls, path: Path) -> _Placement:
        """Return the saved placement, or ``_NOTHING`` when there is none."""
        try:
            raw = json.loads(path.read_text())
            return (
                int(raw["x"]),
                int(raw["y"]),
                int(raw["width"]),
                int(raw["height"]),
            )
        except FileNotFoundError:
            return cls._NOTHING
        except (OSError, ValueError, KeyError, TypeError) as exc:
            logger.warning("ignoring unreadable window geometry %s: %r", path, exc)
            return cls._NOTHING
