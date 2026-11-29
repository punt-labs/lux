"""FramePlacement — the fit-all state shared by every frame in one render pass."""

from __future__ import annotations

import dataclasses
from collections.abc import Mapping
from typing import TYPE_CHECKING, Any, ClassVar

from punt_lux.display.frame_presentation import FramePresentation

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame

__all__ = ["FramePlacement"]


@dataclasses.dataclass(frozen=True, slots=True)
class FramePlacement:
    """The fit-all state shared by every frame in one render pass, and where each goes.

    A frame a fit-all pass tiled is pinned to its cell every frame; any other
    frame takes a cascade slot offset from the previous one, on first use only,
    so the user's own moves and resizes stick.
    """

    fitting: bool
    tile_layout: Mapping[str, tuple[float, float, float, float]]
    default_size: tuple[float, float]

    _CASCADE_BASE: ClassVar[tuple[float, float]] = (30.0, 40.0)
    _CASCADE_STEP: ClassVar[tuple[float, float]] = (30.0, 30.0)

    def place(self, frame: Frame, imgui: Any) -> None:
        """Set the next window's position and size for ``frame``."""
        tiled = self.tile_layout.get(frame.frame_id) if self.fitting else None
        if tiled is not None:
            cond = imgui.Cond_.always.value
            x, y, width, height = tiled
        else:
            cond = imgui.Cond_.first_use_ever.value
            x = self._CASCADE_BASE[0] + frame.cascade_index * self._CASCADE_STEP[0]
            y = self._CASCADE_BASE[1] + frame.cascade_index * self._CASCADE_STEP[1]
            width, height = FramePresentation.initial_size(frame, self.default_size)
        imgui.set_next_window_pos((x, y), cond)
        imgui.set_next_window_size((width, height), cond)
