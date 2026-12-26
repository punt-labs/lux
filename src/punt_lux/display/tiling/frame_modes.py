"""FrameModes -- whether frames tile, and how a mode places one."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.settings import TILE_FRAMES, SettingsStore
from punt_lux.display.tiling.placement import Mode, Placement

if TYPE_CHECKING:
    from collections.abc import Container

    from punt_lux.display.settings import Choice
    from punt_lux.display.tiling.room import Room
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FrameModes"]


@final
class FrameModes:
    """Own the tiling switch.

    A frame is placed by it, by its Room's full-screen flag and by whether it
    floats: free when tiling is off, else full screen, hidden, floating or tiled.

    Full screen belongs to the Room's selected frame; the caller says which.
    """

    _floating: Container[HubScopedKey]  # read only
    _tiling: Choice[bool]
    __slots__ = ("_floating", "_tiling")

    def __new__(
        cls,
        floating: Container[HubScopedKey],
        tiling: Choice[bool] | None = None,  # PY-TS-14 OK: None keeps nothing
    ) -> Self:
        self = super().__new__(cls)
        self._floating = floating
        self._tiling = SettingsStore().choice(TILE_FRAMES) if tiling is None else tiling
        return self

    @property
    def is_tiling(self) -> bool:
        """Return whether frames are tiled (else floating, as before)."""
        return self._tiling.value

    def set_tiling(self, *, on: bool) -> None:
        """Turn tiling on or off."""
        self._tiling.choose(on)

    def placement(
        self,
        frame: HubScopedKey,
        selected: HubScopedKey | None,  # PY-TS-14 OK: no frame is selected
        room: Room,
    ) -> Placement:
        """Return how ``frame`` is placed in ``room``."""
        if not self._tiling.value:
            return Placement.free()
        if room.is_full:
            if frame == selected:
                return Placement(Mode.FULLSCREEN, room.area.region)
            return Placement.hidden()
        if frame in self._floating:
            return Placement.free()
        return Placement(Mode.TILED, room.area.rects[frame])
