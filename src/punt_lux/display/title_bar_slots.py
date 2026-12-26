"""TitleBarSlots -- which buttons a floating frame's title bar holds, and where."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from punt_lux.display.replica import Frame

__all__ = ["TitleBarSlots"]


@final
@dataclass(frozen=True, slots=True)
class TitleBarSlots:
    """The info disc, dash and close button, packed against the right edge.

    They read in that order, as a tile's chip does. ImGui draws the close
    button; a button the frame does not offer leaves no gap. Every length is in
    title-bar heights, so the slots grow with the font size.
    """

    # Where ImGui centres its close button, and the step to the slot left of it.
    _FIRST: ClassVar[float] = 17 / 24
    _PITCH: ClassVar[float] = 18 / 24
    _SIZE: ClassVar[float] = 0.625

    _has_title: bool = True
    _has_dock: bool = True
    _has_end: bool = True

    @classmethod
    def of(cls, frame: Frame) -> Self:
        """Return the slots ``frame``'s declaration and flags ask for.

        ``no_collapse`` withholds the dash, the title bar's collapse control.
        """
        flags = frame.hints.flags
        has_title = not flags.get("no_title_bar", False)
        return cls(
            has_title,
            has_title and not flags.get("no_collapse", False),
            frame.end_button.offered,
        )

    @property
    def has_dock(self) -> bool:
        """Return whether the title bar shows the dash."""
        return self._has_dock

    def size(self, band: float) -> float:
        """Return the side of the square each Lux-drawn button takes."""
        return band * self._SIZE

    def dock_inset(self, band: float) -> float:
        """Return how far the dash's right edge sits from the window's."""
        return self._inset(band, int(self._has_end))

    def info_inset(self, band: float) -> float:
        """Return how far the info disc's right edge sits from the window's."""
        return self._inset(band, int(self._has_end) + int(self._has_dock))

    def reserved_width(self, band: float) -> float:
        """Return the width the buttons take at the title bar's right.

        A frame with no title bar reserves none.
        """
        if not self._has_title:
            return 0.0
        return self.info_inset(band) + self.size(band)

    def _inset(self, band: float, slot: int) -> float:
        return band * (self._FIRST + slot * self._PITCH - self._SIZE / 2)
