"""TiledFrames -- where every frame goes and which is selected, in a render pass."""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, final

from punt_lux.display.dock_bar import DockBar
from punt_lux.display.float_geometry import FloatGeometry
from punt_lux.display.float_stack import FloatStack
from punt_lux.display.float_windows import FloatWindows
from punt_lux.display.kept_layout import KeptLayout
from punt_lux.display.layout_driver import LayoutDriver
from punt_lux.display.replica_frame_port import ReplicaFramePort
from punt_lux.display.room_capture import RoomCapture
from punt_lux.display.tile_names import TileNames
from punt_lux.display.window_placement import TileTitles, WindowPlacement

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
    from punt_lux.display.tiling.room import Room, RoomEntry
    from punt_lux.display.tiling.tile_action import LayoutAction
    from punt_lux.display.tiling.tile_layout import TileLayout
    from punt_lux.wire.model import RemoteEventHandlerInvocation
    from punt_lux.wire.model.geometry import Rect
    from punt_lux.wire.model.hub_id import HubId
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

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
    _float_windows: FloatWindows
    _floats: FloatGeometry
    _stack: FloatStack
    _kept: KeptLayout
    _names: TileNames
    _tile_pending: bool
    __slots__ = (
        "_dock",
        "_driver",
        "_fits",
        "_float_windows",
        "_floats",
        "_kept",
        "_layout",
        "_names",
        "_scenes",
        "_stack",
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
        self._layout = ReplicaFramePort(scenes, emit, self._save_arrival).layout(tiling)
        self._driver = LayoutDriver(self._layout)
        self._names = TileNames(self._layout)
        self._scenes = scenes
        self._fits = fits
        self._floats = FloatGeometry()
        self._stack = FloatStack()
        self._float_windows = FloatWindows(self._stack)
        self._kept = KeptLayout(self._layout, self._floats, fits, self._stack)
        self._tile_pending = False
        self._dock = DockBar(scenes, self._layout.unlooked)
        return self

    def _save_arrival(self) -> None:
        self._kept.save_arrival()

    def assigned(self, key: HubScopedKey) -> str:
        """Read the placement even for a docked frame, without a visible fallback."""
        return self._layout.assigned(key)

    def rooms(self) -> tuple[Room, ...]:
        """Return the Rooms in display order, including their durable identities."""
        return self._layout.rooms.all()

    def room_projection(self, ptys: RemotePools, splits: SplitPositions) -> RoomCapture:
        """Build the read-only view of this layout used at swap time."""
        return RoomCapture(
            self._layout, self._floats, self._stack, self._scenes, ptys, splits
        )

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
        return sorted(docked, key=lambda f: rank(f.key))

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
        """Do what ``action`` asks; a float it puts in front takes that level."""
        for frame in self._layout.apply(action):
            self._stack.lift(frame)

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
        if self._scenes.raise_frame(frame_id, hub) and (
            chosen := self._scenes.frame(frame_id, hub)
        ):
            self._layout.visit(chosen.key)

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
        self._stack.lift(frame)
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
        bounds = self._dock.area_above(viewport)
        self._floats.fit(bounds)
        self._fits.note_font(bounds.y)
        frames = self._sync(frames, bounds)
        keys = [f.key for f in frames]
        self._forget_departed(frames)
        if self._tile_pending:
            self._tile_pending = False
            self._layout.tile_all()
        placements = {
            k: self._floats.decide(k, self._layout.placement(k)) for k in keys
        }
        # A window that appears takes ImGui focus, which would end an edit.
        quiet: frozenset[HubScopedKey] = (
            frozenset(keys) if self.editing.is_naming else frozenset()
        )
        self._driver.note_typing(imgui)
        self._kept.hold(is_dragging=imgui.is_any_mouse_down())
        return WindowPlacement.for_pass(
            free=self._fits.free_window(viewport.work_size, bounds),
            placements=placements,
            frames=frames,
            titles=TileTitles(
                visible=shows_names, renaming=self.editing.terminal.frame
            ),
            theme=theme,
            focus_target=self._driver.focus_for(imgui, panel_held=panel_held),
            selected=self._layout.selected,
            typing=self._driver.typing_reach(imgui, panel_held=panel_held),
            revealed=quiet | self._layout.take_revealed(),
            unlooked=frozenset(self._layout.unlooked),
        )

    def _sync(self, frames: Sequence[Frame], bounds: Rect) -> Sequence[Frame]:
        """Include returning reports in this paint and preserve their float levels."""
        closed = self._scenes.take_closed()
        restored = self._layout.sync(
            [f.key for f in frames],
            bounds,
            [f.key for f in self._scenes.docked_frames()],
            closed,
            self._scenes.departure.sweep.take_successions(),
        )
        for asked in self._scenes.take_asked():
            self._layout.ask_for_a_look(asked)
        for gone in closed:
            self._floats.forget(gone)
            self._fits.forget(gone)
            self._stack.forget(gone)
        for frame in self._scenes.docked_frames():
            self._stack.forget(frame.key)
        return self._scenes.on_screen_frames() if restored else frames

    def _forget_departed(self, frames: Sequence[Frame]) -> None:
        """Forget what a frame that is gone left behind; a docked frame is not gone.

        A frame in the dock bar comes back at the size the user gave it, so what
        the Display remembers of its size outlives its time there.
        """
        held = [*frames, *self._scenes.docked_frames()]
        keys = [f.key for f in held]
        self._floats.keep_only(keys)
        self._fits.keep_only(keys)

    def painted(self, frame: Frame, imgui: Any, *, is_open: bool) -> None:
        """Remember where a floating ``frame`` painted, for when it floats after a tile.

        Call right after the frame's ``begin``.
        """
        self._floats.remember_painted(frame.key, imgui, is_open=is_open)

    def paint_over(
        self, imgui: Any, addressing: AddressRendering, placement: WindowPlacement
    ) -> None:
        """Stack the floats over the tiles, then paint the dock bar and name field.

        Call after all frames have begun. A click on a tile's name is taken here too.
        """
        self._float_windows.raise_over_tiles(
            imgui, placement, addressing.frame_window_label
        )
        self._dock.render(imgui, addressing, self)
        is_clicked = self._names.render(imgui, addressing, placement)
        if is_clicked and not self.editing.is_naming:  # the field holds the keys
            self._driver.reclaim()

    def is_over_name(self, imgui: Any) -> bool:
        """Return whether the pointer is on a tile's name, which is the tile's."""
        return self._names.under(imgui) is not None

    def select_under_pointer(self, frame: Frame, imgui: Any) -> None:
        """Select the hovered frame on a click, or when the pointer moved onto it.

        A click also puts a float in front of those that are away.
        """
        if imgui.is_mouse_clicked(0):
            self._stack.lift(frame.key)
        self._driver.select_under_pointer(frame, imgui)
