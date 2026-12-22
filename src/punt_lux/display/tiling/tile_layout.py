"""TileLayout -- the tree, the selection, the floating set and the full-screen frame."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.display.tiling.direction import Direction
from punt_lux.display.tiling.focus_ring import FocusRing
from punt_lux.display.tiling.gaps import Gaps
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.tiling.split_tree import SplitTree
from punt_lux.display.tiling.tile_action import TileAction
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.display.tiling.frame_port import FramePort
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["TileLayout"]


class TileLayout:
    """Compose one tree and one ring; the only object that applies a TileAction.

    Layout is the Display user's arrangement: it never reaches the Hub. Frames
    keep their tree membership while tiling is off, so turning it on restores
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
    # A floating frame first appears centred at this share of the region.
    _FLOAT_SHARE: ClassVar[float] = 0.6
    _FLOAT_STEP: ClassVar[float] = 30.0

    _port: FramePort
    _gaps: Gaps
    _tree: SplitTree
    _ring: FocusRing
    _floating: list[HubScopedKey]
    _is_full: bool
    _is_tiling: bool
    _region: Rect
    _rects: dict[HubScopedKey, Rect]
    _focus_request: HubScopedKey | None  # PY-TS-14 OK: absence is the contract
    __slots__ = (
        "_floating",
        "_focus_request",
        "_gaps",
        "_is_full",
        "_is_tiling",
        "_port",
        "_rects",
        "_region",
        "_ring",
        "_tree",
    )

    def __new__(
        cls, port: FramePort, gaps: Gaps | None = None
    ) -> Self:  # PY-TS-14 OK: None is the minimal spacing
        self = super().__new__(cls)
        self._port = port
        self._gaps = Gaps.minimal() if gaps is None else gaps
        self._tree = SplitTree()
        self._ring = FocusRing()
        self._floating = []
        self._is_full = False
        self._is_tiling = True
        self._region = Rect(0.0, 0.0, 0.0, 0.0)
        self._rects = {}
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
        return dict(self._rects)

    @property
    def is_tiling(self) -> bool:
        """Return whether frames are tiled (else floating, as before)."""
        return self._is_tiling

    @property
    def is_full_screen(self) -> bool:
        """Return whether the selected frame fills the region."""
        return self._is_full

    def placement(self, frame: HubScopedKey) -> Placement:
        """Return how ``frame`` is placed this pass."""
        if not self._is_tiling:
            return Placement.free()
        if self._is_full:
            if frame == self.selected:
                return Placement(Mode.FULLSCREEN, self._region)
            return Placement.hidden()
        if frame in self._floating:
            return Placement(Mode.FLOATING, self._float_seed(frame))
        return Placement(Mode.TILED, self._rects[frame])

    def take_focus_request(
        self,
    ) -> HubScopedKey | None:  # PY-TS-14 OK: absence is the contract
        """Return the frame that should take window focus once, then clear it."""
        request, self._focus_request = self._focus_request, None
        return request

    # -- what happens to it --------------------------------------------------

    def set_tiling(self, *, on: bool) -> None:
        """Turn tiling on or off; the tree is kept either way."""
        self._is_tiling = on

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
        if self._is_full:
            return
        self._ring.pointer_over(
            frame, moved=moved, button_held=button_held, popup_open=popup_open
        )

    def sync(self, on_screen: Sequence[HubScopedKey], region: Rect) -> None:
        """Reconcile with the frames on screen, in arrival order.

        A frame that left (ended, docked) leaves the tree and its space goes to
        its sibling. A frame that arrived splits the selected tile, takes the
        selection and leaves full screen.
        """
        self._region = region
        live = set(on_screen)
        for gone in [f for f in self._ring.history if f not in live]:
            self._forget(gone)
        for frame in on_screen:
            if frame not in self._ring.history:
                self._arrive(frame)
        self._rects = self._tree.rects(region, self._gaps)

    def apply(self, action: TileAction) -> None:
        """Do what ``action`` asks to the selected frame; ignore what cannot apply."""
        frame = self.selected
        if frame is None or not self._allows(action):
            return
        if action is TileAction.CLOSE:
            self._close(frame)
        elif action is TileAction.TOGGLE_FULLSCREEN:
            self._is_full = not self._is_full
        elif not self._is_full:
            self._arrange(frame, action)
        self._rects = self._tree.rects(self._region, self._gaps)

    # -- internals -----------------------------------------------------------

    def _arrange(self, frame: HubScopedKey, action: TileAction) -> None:
        """Move focus, swap, split or float ``frame`` as ``action`` asks."""
        if action in self._FOCUS:
            self._focus(frame, self._FOCUS[action])
        elif action in self._SWAP:
            self._swap(frame, self._SWAP[action])
        elif action is TileAction.TOGGLE_SPLIT:
            self._tree.toggle_split(frame)
        elif action is TileAction.TOGGLE_FLOAT:
            self._toggle_float(frame)

    def _allows(self, action: TileAction) -> bool:
        """Return whether ``action`` runs now: all of them tiled, only Close not."""
        return self._is_tiling or action is TileAction.CLOSE

    def _select(self, frame: HubScopedKey) -> None:
        if self._is_full and frame != self.selected:
            self._is_full = False
        self._ring.select(frame)
        self._focus_request = frame

    def _arrive(self, frame: HubScopedKey) -> None:
        self._ring.select(frame)
        self._is_full = False
        self._focus_request = frame
        self._tree.insert(self._split_target(frame), frame, self._region, self._gaps)

    def _split_target(self, new: HubScopedKey) -> HubScopedKey:
        """Return the tile a new frame splits: the latest selected one that is tiled."""
        tiled = [f for f in self._ring.history if f in self._tree and f != new]
        return tiled[0] if tiled else new

    def _forget(self, frame: HubScopedKey) -> None:
        self._tree.remove(frame)
        if frame in self._floating:
            self._floating.remove(frame)
        was_selected = frame == self.selected
        self._ring.forget(frame)
        if was_selected:
            self._is_full = False
            self._focus_request = self.selected

    def _close(self, frame: HubScopedKey) -> None:
        if self._port.can_end(frame):
            self._port.end(frame)
            return
        self._port.dock(frame)
        self._forget(frame)

    def _step(
        self, frame: HubScopedKey, direction: Direction
    ) -> HubScopedKey | None:  # PY-TS-14 OK: nothing at an edge
        if frame not in self._tree:
            return None
        near = self._tree.neighbours(frame, direction, self._region, self._gaps)
        return self._ring.most_recent(near) if near else None

    def _focus(self, frame: HubScopedKey, direction: Direction) -> None:
        if (target := self._step(frame, direction)) is not None:
            self._select(target)

    def _swap(self, frame: HubScopedKey, direction: Direction) -> None:
        if (target := self._step(frame, direction)) is not None:
            self._tree.swap(frame, target)

    def _toggle_float(self, frame: HubScopedKey) -> None:
        if frame in self._floating:
            self._floating.remove(frame)
            self._tree.insert(
                self._split_target(frame), frame, self._region, self._gaps
            )
        else:
            self._tree.remove(frame)
            self._floating.append(frame)

    def _float_seed(self, frame: HubScopedKey) -> Rect:
        region = self._region
        width = region.width * self._FLOAT_SHARE
        height = region.height * self._FLOAT_SHARE
        shift = self._floating.index(frame) * self._FLOAT_STEP
        return Rect(
            region.x + (region.width - width) / 2.0 + shift,
            region.y + (region.height - height) / 2.0 + shift,
            width,
            height,
        )
