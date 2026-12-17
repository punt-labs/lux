"""Where Lux's window opens: where the user left it, else the screen-based default."""

from __future__ import annotations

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
        x, y, width, height = self._saved
        if width >= self._MIN_SIZE[0] and height >= self._MIN_SIZE[1]:
            geometry.size = (width, height)
            if any(monitor.contains(x, y) for monitor in self._monitors):
                geometry.position = (x, y)
                geometry.position_mode = hello_imgui.WindowPositionMode.from_coords
        params.callbacks.post_new_frame = self.remember_frame

    def remember_frame(self) -> None:
        """Save the window's placement once it has stopped changing."""
        if self._window is None:
            hello_imgui = import_module("imgui_bundle.hello_imgui")
            self._window = GlfwWindow(
                cast("int", hello_imgui.get_glfw_window_address())
            )
        placement = self._window.placement()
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
        except (OSError, ValueError, KeyError, TypeError):
            logger.warning("ignoring unreadable window geometry %s", path)
            return cls._NOTHING
