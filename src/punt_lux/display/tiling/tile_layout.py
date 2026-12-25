"""TileLayout -- the tiles, the selection, the floating frames and the modes."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.display.tiling.direction import Direction
from punt_lux.display.tiling.floating_frames import FloatingFrames
from punt_lux.display.tiling.focus_ring import FocusRing
from punt_lux.display.tiling.frame_modes import FrameModes
from punt_lux.display.tiling.placement import Placement
from punt_lux.display.tiling.tile_action import TileAction
from punt_lux.display.tiling.tiled_area import TiledArea

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from punt_lux.display.settings import Choice
    from punt_lux.display.tiling.frame_port import FramePort
    from punt_lux.display.tiling.gaps import Gaps
    from punt_lux.wire.model.geometry import Rect
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["TileLayout"]


class TileLayout:
    """Compose one tiled area and one ring; the only object that applies a TileAction.

    Layout is the Display user's arrangement: it never reaches the Hub. Frames
    keep their tiles while tiling is off, so turning it on restores
    the arrangement. The full-screen frame is always the selected one.
    """

    _FOCUS: ClassVar[dict[TileAction, Direction]] = {
        TileAction.FOCUS_LEFT: Direction.LEFT,
        TileAction.FOCUS_UP: Direction.UP,
        TileAction.FOCUS_RIGHT: Direction.RIGHT,
        TileAction.FOCUS_DOWN: Direction.DOWN,
    }
    _SWAP: ClassVar[dict[TileAction, Direction]] = {
        TileAction.SWAP_LEFT: Direction.LEFT,
        TileAction.SWAP_UP: Direction.UP,
        TileAction.SWAP_RIGHT: Direction.RIGHT,
        TileAction.SWAP_DOWN: Direction.DOWN,
    }

    _port: FramePort
    _area: TiledArea
    _ring: FocusRing
    _floats: FloatingFrames
    _modes: FrameModes
    _focus_request: HubScopedKey | None  # PY-TS-14 OK: absence is the contract
    __slots__ = ("_area", "_floats", "_focus_request", "_modes", "_port", "_ring")

    def __new__(
        cls,
        port: FramePort,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
        tiling: Choice[bool] | None = None,  # PY-TS-14 OK: None keeps nothing
    ) -> Self:
        self = super().__new__(cls)
        self._port = port
        self._area = TiledArea(gaps)
        self._ring = FocusRing()
        self._floats = FloatingFrames()
        self._modes = FrameModes(self._floats, tiling)
        self._focus_request = None
        return self

    # -- what the layout answers ---------------------------------------------

    @property
    # PY-TS-14 OK: no frames, no selection
    def selected(self) -> HubScopedKey | None:
        """Return the selected frame: bright border, split target, chord target."""
        return self._ring.selected

    @property
    # PY-TS-14 OK: no frame takes keys
    def input_owner(self) -> HubScopedKey | None:
        """Return where typed keys go: the latest selected frame that takes them."""
        return self._ring.input_owner(self._port.accepts_keys)

    @property
    def rects(self) -> dict[HubScopedKey, Rect]:
        """Return each tile's rect from the last sync."""
        return dict(self._area.rects)

    @property
    def is_tiling(self) -> bool:
        """Return whether frames are tiled (else floating, as before)."""
        return self._modes.is_tiling

    @property
    def is_full_screen(self) -> bool:
        """Return whether the selected frame fills the region."""
        return self._modes.is_full

    def holds(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` is on screen, as of the last change."""
        return frame in self._ring.history

    def placement(self, frame: HubScopedKey) -> Placement:
        """Return how ``frame`` is placed this pass."""
        return self._modes.placement(frame, self.selected, self._area)

    def take_focus_request(
        self,
    ) -> HubScopedKey | None:  # PY-TS-14 OK: absence is the contract
        """Return the frame that should take window focus once, then clear it."""
        request, self._focus_request = self._focus_request, None
        return request

    # -- what happens to it --------------------------------------------------

    def set_tiling(self, *, on: bool) -> None:
        """Turn tiling on or off; the tiles are kept either way."""
        self._modes.set_tiling(on=on)

    def select(self, frame: HubScopedKey) -> None:
        """Select ``frame`` on a user's or a menu's request; it takes window focus."""
        if frame not in self._ring.history:
            return
        self._select(frame)

    def pointer_over(
        self,
        frame: HubScopedKey,
        *,
        moved: bool,
        button_held: bool,
        popup_open: bool,
    ) -> None:
        """Let the pointer move selection to ``frame`` under the ring's rules."""
        if self._modes.is_full:
            return
        before = self.selected
        self._ring.pointer_over(
            frame, moved=moved, button_held=button_held, popup_open=popup_open
        )
        if self.selected != before:
            self._focus_request = self.selected

    def sync(
        self,
        on_screen: Sequence[HubScopedKey],
        region: Rect,
        docked: Collection[HubScopedKey] = (),
    ) -> None:
        """Reconcile with the frames on screen, in arrival order.

        A frame that left (ended, docked) leaves the tiles and its space goes to
        its sibling. A frame that arrived splits the selected tile, takes the
        selection and leaves full screen. A frame in ``docked`` is remembered as
        floating or not, for its return.
        """
        self._area.fit(region)
        live = set(on_screen)
        for gone in [f for f in self._ring.history if f not in live]:
            if gone in docked:
                self._floats.shelve(gone)
            self._forget(gone)
        for frame in on_screen:
            if frame not in self._ring.history:
                self._arrive(frame)
        self._floats.keep_shelved(docked)

    def apply(self, action: TileAction) -> None:
        """Do what ``action`` asks to the selected frame; ignore what cannot apply."""
        frame = self.selected
        if frame is None or not self._allows(action):
            return
        if action is TileAction.CLOSE:
            self._close(frame)
        elif action is TileAction.DOCK_FRAME:
            self._dock(frame)
        elif action is TileAction.TOGGLE_FULLSCREEN:
            self._modes.toggle_full()
        elif not self._modes.is_full:
            self._arrange(frame, action)

    @property
    def has_floating(self) -> bool:
        """Return whether any frame floats above the tiles."""
        return bool(self._floats)

    def tile_all(self) -> None:
        """Tile every floating frame and leave full screen, so every frame shows.

        Each floating frame is tiled as the float toggle does for the selected one.
        """
        self._modes.set_full(on=False)
        for frame in self._floats:
            self._floats.toggle(frame)
            self._area.insert(frame, self._ring.history)

    # -- internals -----------------------------------------------------------

    def _arrange(self, frame: HubScopedKey, action: TileAction) -> None:
        """Move focus, swap, split or float ``frame`` as ``action`` asks."""
        if action in self._FOCUS:
            self._focus(frame, self._FOCUS[action])
        elif action in self._SWAP:
            self._swap(frame, self._SWAP[action])
        elif action is TileAction.TOGGLE_SPLIT:
            self._area.toggle_split(frame)
        elif action is TileAction.TOGGLE_FLOAT:
            self._toggle_float(frame)

    def _allows(self, action: TileAction) -> bool:
        """Return whether ``action`` runs now: untiled, only Close and Dock do."""
        leaving = (TileAction.CLOSE, TileAction.DOCK_FRAME)
        return self._modes.is_tiling or action in leaving

    def _select(self, frame: HubScopedKey) -> None:
        if frame != self.selected:
            self._modes.set_full(on=False)
        self._ring.select(frame)
        self._focus_request = frame

    def _arrive(self, frame: HubScopedKey) -> None:
        self._ring.select(frame)
        self._modes.set_full(on=False)
        self._focus_request = frame
        default = self._port.floats_by_default(frame)
        if self._floats.admit(frame, floats_by_default=default):
            return
        self._area.insert(frame, self._ring.history)

    def _forget(self, frame: HubScopedKey) -> None:
        self._area.remove(frame)
        self._floats.forget(frame)
        was_selected = frame == self.selected
        self._ring.forget(frame)
        if was_selected:
            self._modes.set_full(on=False)
            self._focus_request = self.selected

    def _close(self, frame: HubScopedKey) -> None:
        if self._port.can_end(frame):
            self._port.end(frame)
            return
        self._dock(frame)

    def _dock(self, frame: HubScopedKey) -> None:
        self._port.dock(frame)
        self._floats.shelve(frame)
        self._forget(frame)

    def _step(
        self, frame: HubScopedKey, direction: Direction
    ) -> HubScopedKey | None:  # PY-TS-14 OK: nothing at an edge
        if frame not in self._area:
            return None
        near = self._area.neighbours(frame, direction)
        return self._ring.most_recent(near) if near else None

    def _focus(self, frame: HubScopedKey, direction: Direction) -> None:
        if (target := self._step(frame, direction)) is not None:
            self._select(target)

    def _swap(self, frame: HubScopedKey, direction: Direction) -> None:
        if (target := self._step(frame, direction)) is not None:
            self._area.swap(frame, target)

    def _toggle_float(self, frame: HubScopedKey) -> None:
        if self._floats.toggle(frame):
            self._area.remove(frame)
            self._focus_request = frame
        else:
            self._area.insert(frame, self._ring.history)
