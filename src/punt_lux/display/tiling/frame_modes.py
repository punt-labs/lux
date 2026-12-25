"""FrameModes -- whether frames tile, and whether one fills the region."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.settings import TILE_FRAMES, SettingsStore
from punt_lux.display.tiling.placement import Mode, Placement

if TYPE_CHECKING:
    from collections.abc import Container

    from punt_lux.display.settings import Choice
    from punt_lux.display.tiling.tiled_area import TiledArea
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FrameModes"]


@final
class FrameModes:
    """Own the tiling switch and the full-screen flag.

    A frame is placed by them and by whether it floats: free when tiling is off,
    else full screen, hidden, floating or tiled.

    Full screen belongs to whichever frame is selected; the caller says which.
    """

    _floating: Container[HubScopedKey]  # read only
    _is_full: bool
    _tiling: Choice[bool]
    __slots__ = ("_floating", "_is_full", "_tiling")

    def __new__(
        cls,
        floating: Container[HubScopedKey],
        tiling: Choice[bool] | None = None,  # PY-TS-14 OK: None keeps nothing
    ) -> Self:
        self = super().__new__(cls)
        self._floating = floating
        self._is_full = False
        self._tiling = SettingsStore().choice(TILE_FRAMES) if tiling is None else tiling
        return self

    @property
    def is_tiling(self) -> bool:
        """Return whether frames are tiled (else floating, as before)."""
        return self._tiling.value

    def set_tiling(self, *, on: bool) -> None:
        """Turn tiling on or off."""
        self._tiling.choose(on)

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

    def placement(
        self,
        frame: HubScopedKey,
        selected: HubScopedKey | None,  # PY-TS-14 OK: no frame is selected
        area: TiledArea,
    ) -> Placement:
        """Return how ``frame`` is placed over ``area``."""
        if not self._tiling.value:
            return Placement.free()
        if self._is_full:
            if frame == selected:
                return Placement(Mode.FULLSCREEN, area.region)
            return Placement.hidden()
        if frame in self._floating:
            return Placement.free()
        return Placement(Mode.TILED, area.rects[frame])
