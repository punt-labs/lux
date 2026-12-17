"""The one rule for how large Lux's window is when the user has not chosen."""

from __future__ import annotations

from typing import ClassVar, Self, final

from punt_lux.display.monitor_work_area import MonitorWorkArea


@final
class DefaultWindowSize:
    """Seventy percent of the usable width and eighty of the height, with a floor.

    Startup and the View menu's reset-size both ask this class, so the two
    cannot disagree about what "default" means.
    """

    __slots__ = ("_work_area",)

    _WIDTH_SHARE: ClassVar[float] = 0.7
    _HEIGHT_SHARE: ClassVar[float] = 0.8
    _FLOOR: ClassVar[tuple[int, int]] = (1200, 800)

    _work_area: MonitorWorkArea

    def __new__(cls, work_area: MonitorWorkArea) -> Self:
        self = super().__new__(cls)
        self._work_area = work_area
        return self

    @classmethod
    def for_work_area(cls, work_area: MonitorWorkArea) -> Self:
        """Return the rule applied to ``work_area``."""
        return cls(work_area)

    @classmethod
    def on_primary_monitor(cls) -> Self:
        """Return the rule applied to the primary monitor, measured now."""
        return cls(MonitorWorkArea.primary())

    @classmethod
    def on_monitor_at(cls, x: int, y: int) -> Self:
        """Return the rule applied to the monitor holding the screen point."""
        return cls(MonitorWorkArea.containing(x, y))

    def size(self) -> tuple[int, int]:
        """Return the default window size as ``(width, height)`` in screen units.

        The floor gives way to a work area smaller than it, so the window never
        exceeds the screen it opens on.
        """
        min_width, min_height = self._work_area.capped(*self._FLOOR)
        return (
            max(min_width, int(self._work_area.width * self._WIDTH_SHARE)),
            max(min_height, int(self._work_area.height * self._HEIGHT_SHARE)),
        )
