"""FrameModes -- whether frames tile, which float, and whether one fills the region."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FrameModes"]


@final
class FrameModes:
    """Own the tiling switch, the floating set and the full-screen flag.

    A frame is placed by them: free when tiling is off, else full screen,
    hidden, floating or tiled.

    Full screen belongs to whichever frame is selected; the caller says which.
    """

    # A floating frame first appears centred at this share of the region.
    _FLOAT_SHARE: ClassVar[float] = 0.6
    _FLOAT_STEP: ClassVar[float] = 30.0

    _floating: list[HubScopedKey]
    _is_full: bool
    _is_tiling: bool
    __slots__ = ("_floating", "_is_full", "_is_tiling")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._floating = []
        self._is_full = False
        self._is_tiling = True
        return self

    @property
    def is_tiling(self) -> bool:
        """Return whether frames are tiled (else floating, as before)."""
        return self._is_tiling

    def set_tiling(self, *, on: bool) -> None:
        """Turn tiling on or off."""
        self._is_tiling = on

    @property
    def is_full(self) -> bool:
        """Return whether the selected frame fills the region."""
        return self._is_full

    def set_full(self, *, on: bool) -> None:
        """Make the selected frame fill the region, or give the region back."""
        self._is_full = on

    def toggle_full(self) -> None:
        """Flip full screen."""
        self._is_full = not self._is_full

    def toggle_float(self, frame: HubScopedKey) -> bool:
        """Float ``frame``, or tile it again; return whether it floats now."""
        if frame in self._floating:
            self._floating.remove(frame)
            return False
        self._floating.append(frame)
        return True

    def forget(self, frame: HubScopedKey) -> None:
        """Drop ``frame`` from the floating set when it leaves."""
        if frame in self._floating:
            self._floating.remove(frame)

    def placement(
        self,
        frame: HubScopedKey,
        selected: HubScopedKey | None,  # PY-TS-14 OK: no frame is selected
        region: Rect,
        tiles: Mapping[HubScopedKey, Rect],
    ) -> Placement:
        """Return how ``frame`` is placed."""
        if not self._is_tiling:
            return Placement.free()
        if self._is_full:
            if frame == selected:
                return Placement(Mode.FULLSCREEN, region)
            return Placement.hidden()
        if frame in self._floating:
            return Placement(Mode.FLOATING, self._float_seed(frame, region))
        return Placement(Mode.TILED, tiles[frame])

    def _float_seed(self, frame: HubScopedKey, region: Rect) -> Rect:
        width = region.width * self._FLOAT_SHARE
        height = region.height * self._FLOAT_SHARE
        shift = self._floating.index(frame) * self._FLOAT_STEP
        return Rect(
            region.x + (region.width - width) / 2.0 + shift,
            region.y + (region.height - height) / 2.0 + shift,
            width,
            height,
        )
