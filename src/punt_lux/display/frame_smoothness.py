"""FrameSmoothness -- the frame meter and the window that shows what it measured."""

from __future__ import annotations

from typing import Any, Self, final

from punt_lux.display.frame_meter import FrameMeter
from punt_lux.display.perf_window import PerfWindow

__all__ = ["FrameSmoothness"]


@final
class FrameSmoothness:
    """Own the one frame meter and the Performance window that reads it.

    The frame turn feeds the meter at every swap, the ``frame_perf`` query and the
    window read its summary from it, and the render loop knows only this object.
    """

    _meter: FrameMeter
    _window: PerfWindow
    __slots__ = ("_meter", "_window")

    def __new__(cls, *, meter: FrameMeter, window: PerfWindow) -> Self:
        self = super().__new__(cls)
        self._meter = meter
        self._window = window
        return self

    @classmethod
    def standard(cls) -> Self:
        """Build the Display's own meter and a window over it."""
        meter = FrameMeter.standard()
        return cls(meter=meter, window=PerfWindow.standard(meter.summary))

    @property
    def meter(self) -> FrameMeter:
        """Return the meter the frame turn feeds."""
        return self._meter

    def open_window(self) -> None:
        """Show the Performance window."""
        self._window.open()

    @property
    def has_focus(self) -> bool:
        """Return whether the Performance window reads the keyboard."""
        return self._window.has_focus

    def take_close(self) -> bool:
        """Shut the Performance window if it has focus and say whether it did."""
        return self._window.take_close()

    @property
    def raised_at(self) -> int:
        """Return when the Performance window was last opened or clicked."""
        return self._window.raised_at

    def render(self, imgui: Any) -> None:
        """Draw the Performance window while it is open."""
        self._window.render(imgui)
