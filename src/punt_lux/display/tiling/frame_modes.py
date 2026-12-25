"""FrameModes -- whether frames tile, which float, and whether one fills the region."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.display.settings import TILE_FRAMES, SettingsStore
from punt_lux.display.tiling.placement import Mode, Placement

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.display.settings import Choice
    from punt_lux.wire.model.geometry import Rect
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["FrameModes"]


@final
class FrameModes:
    """Own the tiling switch, the floating set and the full-screen flag.

    A frame is placed by them: free when tiling is off, else full screen,
    hidden, floating or tiled.

    Full screen belongs to whichever frame is selected; the caller says which.
    """

    _floating: set[HubScopedKey]
    _is_full: bool
    _tiling: Choice[bool]
    __slots__ = ("_floating", "_is_full", "_tiling")

    def __new__(
        cls,
        tiling: Choice[bool] | None = None,  # PY-TS-14 OK: None keeps nothing
    ) -> Self:
        self = super().__new__(cls)
        self._floating = set()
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

    def toggle_float(self, frame: HubScopedKey) -> bool:
        """Float ``frame``, or tile it again; return whether it floats now."""
        if frame in self._floating:
            self._floating.remove(frame)
            return False
        self._floating.add(frame)
        return True

    def floating(self) -> list[HubScopedKey]:
        """Return the frames that float now."""
        return list(self._floating)

    def float_by_default(self, frame: HubScopedKey) -> None:
        """Float ``frame``, which its sender declared floating."""
        self._floating.add(frame)

    def forget(self, frame: HubScopedKey) -> None:
        """Drop ``frame`` from the floating set when it leaves."""
        self._floating.discard(frame)

    def placement(
        self,
        frame: HubScopedKey,
        selected: HubScopedKey | None,  # PY-TS-14 OK: no frame is selected
        region: Rect,
        tiles: Mapping[HubScopedKey, Rect],
    ) -> Placement:
        """Return how ``frame`` is placed."""
        if not self._tiling.value:
            return Placement.free()
        if self._is_full:
            if frame == selected:
                return Placement(Mode.FULLSCREEN, region)
            return Placement.hidden()
        if frame in self._floating:
            return Placement.free()
        return Placement(Mode.TILED, tiles[frame])
