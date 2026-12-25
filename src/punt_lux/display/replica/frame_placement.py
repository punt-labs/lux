"""FramePlacement -- a frame's visibility, active tab, and cascade slot.

Grouped into one composed value because :meth:`Frame.presentation` already
reports them as one unit, and all three change together under the same two
gestures (minimize/restore) a frame's placement -- never its content --
answers to.
"""

from __future__ import annotations

from itertools import count
from typing import ClassVar, Self, final

from punt_lux.display.replica.frame_visibility import FrameVisibility

__all__ = ["FramePlacement"]


@final
class FramePlacement:
    """Where a frame is on screen: visibility, active tab, cascade slot."""

    # One count for every frame, so docked frames compare by when they docked.
    _DOCKINGS: ClassVar[count[int]] = count(1)

    _docked_at: int  # 0 while on screen
    _active_tab: str | None
    _cascade_index: int
    __slots__ = ("_active_tab", "_cascade_index", "_docked_at")

    def __new__(
        cls,
        *,
        visibility: FrameVisibility = FrameVisibility.ON_SCREEN,
        active_tab: str | None = None,
        cascade_index: int = 0,
    ) -> Self:
        self = super().__new__(cls)
        self._docked_at = (
            next(cls._DOCKINGS) if visibility is FrameVisibility.DOCKED else 0
        )
        self._active_tab = active_tab
        self._cascade_index = cascade_index
        return self

    @property
    def visibility(self) -> FrameVisibility:
        if self._docked_at:
            return FrameVisibility.DOCKED
        return FrameVisibility.ON_SCREEN

    @property
    def is_on_screen(self) -> bool:
        return not self._docked_at

    @property
    def is_docked(self) -> bool:
        return self._docked_at > 0

    @property
    def active_tab(self) -> str | None:
        return self._active_tab

    @active_tab.setter
    def active_tab(self, value: str | None) -> None:
        self._active_tab = value

    @property
    def cascade_index(self) -> int:
        return self._cascade_index

    @property
    def docked_at(self) -> int:
        """Where this docking falls among all dockings; larger is later, 0 is none."""
        return self._docked_at

    def minimize(self) -> None:
        if not self.is_docked:
            self._docked_at = next(self._DOCKINGS)

    def restore(self) -> None:
        self._docked_at = 0
