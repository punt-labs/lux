"""TiledFrames -- where every frame goes and which is selected, in a render pass."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.dock_bar import DockBar
from punt_lux.display.float_geometry import FloatGeometry
from punt_lux.display.layout_driver import LayoutDriver
from punt_lux.display.replica_frame_port import ReplicaFramePort
from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.tiling.tile_layout import TileLayout
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.geometry import Rect
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.settings import Choice
    from punt_lux.display.tiling.room import RoomEntry
    from punt_lux.display.tiling.tile_action import LayoutAction
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.hub_id import HubId

__all__ = ["TiledFrames"]

_DEFAULT_THEME = LuxTheme.dark()


@final
class TiledFrames:
    """Own the tile layout, the selection and Tile All for one Display.

    The render loop gives it events (frames on screen, a frame raised or clicked,
    the pointer, a menu toggle) and asks it for one ``WindowPlacement`` per pass.
    Tile All undocks every docked frame and tiles every floating one, once.
    """

    _layout: TileLayout
    _driver: LayoutDriver
    _scenes: SceneReplica
    _fits: ContentFits
    _floats: FloatGeometry
    _tile_pending: bool
    __slots__ = (
        "_driver",
        "_fits",
        "_floats",
        "_layout",
        "_scenes",
        "_tile_pending",
    )

    def __new__(
        cls,
        scenes: SceneReplica,
        emit: Callable[[RemoteEventHandlerInvocation], None],
        fits: ContentFits,
        tiling: Choice[bool] | None = None,  # PY-TS-14 OK: None keeps nothing
    ) -> Self:
        """Build the layout over ``scenes``; ``emit`` queues a frame end for the Hub."""
        self = super().__new__(cls)
        self._layout = TileLayout(ReplicaFramePort(scenes, emit), tiling=tiling)
        self._driver = LayoutDriver(self._layout)
        self._scenes = scenes
        self._fits = fits
        self._floats = FloatGeometry()
        self._tile_pending = False
        return self

    @property
    def is_tiling(self) -> bool:
        """Return whether frames tile, as opposed to floating."""
        return self._layout.is_tiling

    @property
    def selected(self) -> HubScopedKey | None:  # PY-TS-14 OK: nothing may be selected
        """Return the selected frame."""
        return self._layout.selected

    @property
    def input_owner(self) -> HubScopedKey | None:  # PY-TS-14 OK: no frame may read keys
        """Return the frame typed keys reach."""
        return self._layout.input_owner

    def set_tiling(self, *, on: bool) -> None:
        """Turn tiling on or off; frames keep their place in the tree either way."""
        self._layout.set_tiling(on=on)

    def undock_last(self) -> None:
        """Bring back the frame docked latest, tiled or floating as it was."""
        self._scenes.restore_last_docked()

    def apply(self, action: LayoutAction) -> None:
        """Do what ``action`` asks to the selected frame."""
        self._layout.apply(action)

    def reclaim_focus(self) -> None:
        """Ask again for window focus on the frame that reads the keys."""
        self._driver.reclaim()

    def toggle_tiling(self) -> None:
        """Flip tiling, as the Lux > Settings switch does."""
        self.set_tiling(on=not self.is_tiling)

    @property
    def has_floating(self) -> bool:
        """Return whether any frame floats above the tiles."""
        return self._layout.has_floating

    @property
    def can_tile_all(self) -> bool:
        """Return whether Tile All has work: tiling is on and a frame is untiled.

        A docked frame counts, and a floating one in the current Room.
        """
        return self.is_tiling and (
            bool(self._scenes.docked_frames()) or self.has_floating
        )

    def tile_all(self) -> None:
        """Undock every docked frame and tile the Room's floats on the next pass."""
        for frame in self._scenes.docked_frames():
            frame.restore()
        self._tile_pending = True

    def raise_frame(self, frame_id: str, hub: HubId) -> None:
        """Raise the frame a menu chose, and go to the Room that holds it."""
        if self._scenes.raise_frame(frame_id, hub):
            self._layout.visit(HubScopedKey(hub, frame_id))

    @property
    def current_room(self) -> int:
        """Return the number of the Room on screen."""
        return self._layout.rooms.current.number

    def room_entries(self) -> tuple[RoomEntry, ...]:
        """Return the Rooms the dock bar lists."""
        return self._layout.rooms.entries()

    def offered_rooms(self) -> tuple[int, ...]:
        """Return the Rooms a frame may be moved to from a menu."""
        return self._layout.rooms.offered()

    def room_of(self, frame: HubScopedKey) -> int:
        """Return the Room of a frame on screen.

        One the layout has yet to place opens in the current Room.
        """
        rooms = self._layout.rooms
        return rooms.holding(frame).number if frame in rooms else self.current_room

    def raised(self, frame: HubScopedKey) -> None:
        """Select ``frame``, which a menu or the Hub brought forward."""
        self._layout.select(frame)

    def begin_pass(
        self,
        frames: Sequence[Frame],
        imgui: Any,
        *,
        shows_names: bool = True,
        theme: LuxTheme = _DEFAULT_THEME,
        panel_held: bool = False,
    ) -> WindowPlacement:
        """Reconcile the layout with ``frames`` and place each of them for this pass.

        ``shows_names`` says whether each tile paints its name into its border,
        and ``panel_held`` whether a panel of the Display's own had focus.
        """
        # The viewport's work area is what the menu bar leaves.
        viewport = imgui.get_main_viewport()
        region = viewport.work_size
        bounds = self._bounds(viewport.work_pos, region)
        keys = [HubScopedKey(f.hub, f.frame_id) for f in frames]
        docked = {HubScopedKey(f.hub, f.frame_id) for f in self._scenes.docked_frames()}
        self._layout.sync(keys, bounds, docked)
        self._forget_departed(frames)
        if self._tile_pending:
            self._tile_pending = False
            self._layout.tile_all()
        placements = {
            k: self._floats.decide(k, self._layout.placement(k)) for k in keys
        }
        return WindowPlacement.for_pass(
            region,
            placements=placements,
            frames=self._shown(frames, placements),
            fits=self._fits,
            is_tiling=self._layout.is_tiling,
            shows_names=shows_names,
            theme=theme,
            focus_target=self._driver.focus_for(imgui, panel_held=panel_held),
            selected=self._layout.selected,
            revealed=self._layout.take_revealed(),
        )

    @staticmethod
    def _shown(
        frames: Sequence[Frame], placements: dict[HubScopedKey, Placement]
    ) -> list[Frame]:
        """Drop the frames a full-screen frame hides: they are not begun at all."""
        return [
            f
            for f in frames
            if placements[HubScopedKey(f.hub, f.frame_id)].mode is not Mode.HIDDEN
        ]

    def _forget_departed(self, frames: Sequence[Frame]) -> None:
        """Forget what a frame that is gone left behind; a docked frame is not gone.

        A frame in the dock bar comes back at the size the user gave it, so what
        the Display remembers of its size outlives its time there.
        """
        held = [*frames, *self._scenes.docked_frames()]
        self._floats.keep_only(HubScopedKey(f.hub, f.frame_id) for f in held)
        self._fits.keep_only(f.frame_id for f in held)

    def painted(self, frame: Frame, imgui: Any, *, is_open: bool) -> None:
        """Remember where a floating ``frame`` painted, for when it floats after a tile.

        Call right after the frame's ``begin``; a tile's rect is the layout's, not
        the frame's own, so it is not remembered.
        """
        key = HubScopedKey(frame.hub, frame.frame_id)
        if self._layout.placement(key).mode in (Mode.FREE, Mode.FLOATING):
            pos, size = imgui.get_window_pos(), imgui.get_window_size()
            self._floats.remember(
                key,
                Rect(pos.x, pos.y, size.x, size.y),
                is_open=is_open,
            )

    def paint_dock(self, imgui: Any, addressing: AddressRendering) -> None:
        """Paint the dock bar tiles leave room for, and act on a click in it."""
        DockBar(imgui, self._scenes, addressing).render(self)

    @staticmethod
    def _bounds(origin: Any, region: Any) -> Rect:
        """Return the area tiles fill: the region, less the dock bar."""
        return Rect(origin.x, origin.y, region.x, region.y - DockBar.height())

    def select_under_pointer(self, frame: Frame, imgui: Any) -> None:
        """Select the hovered frame on a click, or when the pointer moved onto it."""
        self._driver.select_under_pointer(frame, imgui)
