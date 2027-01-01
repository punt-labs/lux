"""TiledFrames -- where every frame goes and which is selected, in a render pass."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.dock_bar import DockBar
from punt_lux.display.float_geometry import FloatGeometry
from punt_lux.display.kept_layout import KeptLayout
from punt_lux.display.layout_driver import LayoutDriver
from punt_lux.display.replica_frame_port import ReplicaFramePort
from punt_lux.display.room_capture import RoomCapture
from punt_lux.display.tile_names import TileNames
from punt_lux.display.tiling.placement import Mode, Placement
from punt_lux.display.window_placement import WindowPlacement
from punt_lux.wire.model.hub_scoped_key import HubScopedKey

if TYPE_CHECKING:
    from collections.abc import Callable, Sequence

    from punt_lux.display.content_fits import ContentFits
    from punt_lux.display.display_log import ErrorRecorder
    from punt_lux.display.replica import Frame, SceneReplica
    from punt_lux.display.replica.address_rendering import AddressRendering
    from punt_lux.display.settings import Choice
    from punt_lux.display.settings.rooms_file import RoomsFile
    from punt_lux.display.settings.split_positions import SplitPositions
    from punt_lux.display.terminal.remote_pools import RemotePools
    from punt_lux.display.theme.lux_theme import LuxTheme
    from punt_lux.display.tiling.name_editing import NameEditing
    from punt_lux.display.tiling.room import RoomEntry
    from punt_lux.display.tiling.tile_action import LayoutAction
    from punt_lux.display.tiling.tile_layout import TileLayout
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.hub_id import HubId

__all__ = ["TiledFrames"]


@final
class TiledFrames:
    """Own the tile layout, the selection and Tile All for one Display.

    The render loop gives it events (frames on screen, a frame raised or clicked,
    the pointer, a menu toggle) and asks it for one ``WindowPlacement`` per pass.
    Tile All undocks every docked frame and tiles every floating one, once.
    """

    _layout: TileLayout
    _dock: DockBar
    _driver: LayoutDriver
    _scenes: SceneReplica
    _fits: ContentFits
    _floats: FloatGeometry
    _kept: KeptLayout
    _names: TileNames
    _tile_pending: bool
    __slots__ = (
        "_dock",
        "_driver",
        "_fits",
        "_floats",
        "_kept",
        "_layout",
        "_names",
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
        self._layout = ReplicaFramePort(scenes, emit).layout(tiling)
        self._driver = LayoutDriver(self._layout)
        self._names = TileNames(self._layout)
        self._scenes = scenes
        self._fits = fits
        self._floats = FloatGeometry()
        self._kept = KeptLayout(self._layout, self._floats, fits)
        self._tile_pending = False
        self._dock = DockBar(scenes, self._layout.unlooked)
        return self

    def capture(self, terminals: RemotePools, splits: SplitPositions) -> RoomCapture:
        """Build the read-only view of this layout used at swap time."""
        return RoomCapture(self._layout, self._floats, self._scenes, terminals, splits)

    def keep(
        self,
        record_error: ErrorRecorder,
        file: RoomsFile | None = None,  # PY-TS-14 OK: None is the user's own file
    ) -> None:
        """Restore the saved layout, and keep it up to date from here on."""
        self._kept.start(record_error, file)

    def save(self) -> None:
        """Save the layout as it stands now, as the Display stops."""
        self._kept.save()

    def dock_order(self, docked: Sequence[Frame]) -> list[Frame]:
        """Return the docked frames from left to right."""
        rank = self._layout.dock_rank
        return sorted(docked, key=lambda f: rank(HubScopedKey(f.hub, f.frame_id)))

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

    def undock_last(self) -> None:
        """Bring back the frame docked latest, tiled or floating as it was."""
        if docked := self.dock_order(self._scenes.docked_frames()):
            self._scenes.raise_frame(docked[-1].frame_id, docked[-1].hub)

    def apply(self, action: LayoutAction) -> None:
        """Do what ``action`` asks to the selected frame."""
        self._layout.apply(action)

    @property
    def editing(self) -> NameEditing:
        """Return the name fields, of which one is open at a time."""
        return self._layout.editing

    def reclaim_focus(self) -> None:
        """Ask again for window focus on the frame that reads the keys."""
        self._driver.reclaim()

    def toggle_tiling(self) -> None:
        """Flip tiling, as the Lux > Settings switch does."""
        self._layout.set_tiling(on=not self._layout.is_tiling)

    @property
    def can_tile_all(self) -> bool:
        """Return whether Tile All has work: tiling is on and a frame is untiled.

        A docked frame counts, and a floating one in the current Room.
        """
        return self._layout.is_tiling and (
            bool(self._scenes.docked_frames()) or self._layout.has_floating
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

    def is_unlooked(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` carries a dot."""
        return frame in self._layout.unlooked

    @property
    def current_room(self) -> int:
        """Return the number of the Room on screen."""
        return self._layout.rooms.current.number

    def room_entries(self) -> tuple[RoomEntry, ...]:
        """Return the Rooms the dock bar lists."""
        return self._layout.room_entries()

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
        theme: LuxTheme,
        panel_held: bool = False,
    ) -> WindowPlacement:
        """Reconcile the layout with ``frames`` and place each of them for this pass.

        ``shows_names`` says whether each tile paints its name into its border,
        and ``panel_held`` whether a panel of the Display's own had focus.
        """
        # The viewport's work area is what the menu bar leaves.
        viewport = imgui.get_main_viewport()
        region = viewport.work_size
        bounds = self._dock.area_above(viewport)
        keys = [HubScopedKey(f.hub, f.frame_id) for f in frames]
        docked = [HubScopedKey(f.hub, f.frame_id) for f in self._scenes.docked_frames()]
        closed = self._scenes.take_closed()
        self._floats.fit(bounds)
        self._fits.note_font(bounds.y)
        successions = self._scenes.departure.sweep.take_successions()
        self._layout.sync(keys, bounds, docked, closed, successions)
        for asked in self._scenes.take_asked():
            self._layout.ask_for_a_look(asked)
        for gone in closed:
            self._floats.forget(gone)
            self._fits.forget(gone)
        self._forget_departed(frames)
        if self._tile_pending:
            self._tile_pending = False
            self._layout.tile_all()
        placements = {
            k: self._floats.decide(k, self._layout.placement(k)) for k in keys
        }
        # A window that appears takes ImGui focus, which would end an edit.
        quiet = frozenset(keys) if self.editing.is_naming else frozenset[HubScopedKey]()
        self._driver.note_typing(imgui)
        self._kept.hold(is_dragging=imgui.is_any_mouse_down())
        return WindowPlacement.for_pass(
            region,
            placements=placements,
            frames=self._shown(frames, placements),
            fits=self._fits,
            shows_names=shows_names,
            renaming=self.editing.terminal.frame,
            theme=theme,
            focus_target=self._driver.focus_for(imgui, panel_held=panel_held),
            selected=self._layout.selected,
            typing=self._driver.typing_reach(imgui, panel_held=panel_held),
            revealed=quiet | self._layout.take_revealed(),
            unlooked=frozenset(self._layout.unlooked),
            work_area=bounds,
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
        keys = [HubScopedKey(f.hub, f.frame_id) for f in held]
        self._floats.keep_only(keys)
        self._fits.keep_only(keys)

    def painted(self, frame: Frame, imgui: Any, *, is_open: bool) -> None:
        """Remember where a floating ``frame`` painted, for when it floats after a tile.

        Call right after the frame's ``begin``; a tile's rect is the layout's, not
        the frame's own, so it is not remembered.
        """
        key = HubScopedKey(frame.hub, frame.frame_id)
        if self._layout.placement(key).mode in (Mode.FREE, Mode.FLOATING):
            self._floats.remember_painted(key, imgui, is_open=is_open)

    def paint_over(
        self, imgui: Any, addressing: AddressRendering, placement: WindowPlacement
    ) -> None:
        """Paint what lies over the frames: the dock bar and a terminal's field.

        A click on a tile's name is taken here too.
        """
        self._dock.render(imgui, addressing, self)
        is_clicked = self._names.render(imgui, addressing, placement)
        if is_clicked and not self.editing.is_naming:  # the field holds the keys
            self._driver.reclaim()

    def is_over_name(self, imgui: Any) -> bool:
        """Return whether the pointer is on a tile's name, which is the tile's."""
        return self._names.under(imgui) is not None

    def select_under_pointer(self, frame: Frame, imgui: Any) -> None:
        """Select the hovered frame on a click, or when the pointer moved onto it."""
        self._driver.select_under_pointer(frame, imgui)
