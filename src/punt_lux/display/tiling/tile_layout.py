"""TileLayout -- the Rooms, the selection, the floating frames and the modes."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.display.tiling.floating_frames import FloatingFrames
from punt_lux.display.tiling.focus_ring import FocusRing
from punt_lux.display.tiling.frame_modes import FrameModes
from punt_lux.display.tiling.frame_port import PlacementSink
from punt_lux.display.tiling.name_editing import NameEditing
from punt_lux.display.tiling.neighbour_steps import NeighbourSteps
from punt_lux.display.tiling.place_memory import PlaceMemory
from punt_lux.display.tiling.placement import Placement
from punt_lux.display.tiling.rooms import Rooms
from punt_lux.display.tiling.tile_action import (
    MoveToRoom,
    NameRoom,
    RenameTerminal,
    SwitchRoom,
    TileAction,
)

if TYPE_CHECKING:
    from collections.abc import Collection, Sequence

    from punt_lux.display.settings import Choice
    from punt_lux.display.tiling.frame_port import FramePort
    from punt_lux.display.tiling.gaps import Gaps
    from punt_lux.display.tiling.layout_snapshot import LayoutSnapshot
    from punt_lux.display.tiling.room import Room, RoomEntry
    from punt_lux.display.tiling.tile_action import LayoutAction
    from punt_lux.display.tiling.unlooked import Unlooked
    from punt_lux.wire.model.geometry import Rect
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["TileLayout"]


class TileLayout:
    """Compose the Rooms and one ring; the only object that applies an action.

    Only assignments and visibility go to the owning Hub. Frames
    keep their tiles while tiling is off, so turning it on restores
    the arrangement. Selection, full screen and typing are the current Room's:
    the selected frame of a Room is its most recent one in the ring.
    """

    _port: FramePort
    _rooms: Rooms
    _ring: FocusRing
    _floats: FloatingFrames
    _modes: FrameModes
    _memory: PlaceMemory
    _editing: NameEditing
    _steps: NeighbourSteps
    _focus_request: HubScopedKey | None  # PY-TS-14 OK: absence is the contract
    _seen: frozenset[HubScopedKey]  # on screen when last asked, or new since
    __slots__ = (
        "_editing",
        "_floats",
        "_focus_request",
        "_memory",
        "_modes",
        "_port",
        "_ring",
        "_rooms",
        "_seen",
        "_steps",
    )

    def __new__(
        cls,
        port: FramePort,
        gaps: Gaps | None = None,  # PY-TS-14 OK: None is the minimal spacing
        tiling: Choice[bool] | None = None,  # PY-TS-14 OK: None keeps nothing
    ) -> Self:
        self = super().__new__(cls)
        self._port = port
        self._rooms = Rooms(gaps)
        self._ring = FocusRing()
        self._steps = NeighbourSteps(self._rooms, self._ring)
        self._floats = FloatingFrames()
        self._modes = FrameModes(self._floats, tiling)
        self._memory = PlaceMemory(self._rooms, self._floats, self._ring)
        self._focus_request = None
        self._seen = frozenset()
        self._editing = NameEditing(self._rooms, port)
        return self

    # -- what the layout answers ---------------------------------------------

    @property
    # PY-TS-14 OK: no frames, no selection
    def selected(self) -> HubScopedKey | None:
        """Return the selected frame: bright border, split target, chord target."""
        return self._selected_in(self._rooms.current)

    @property
    # PY-TS-14 OK: no frame takes keys
    def input_owner(self) -> HubScopedKey | None:
        """Return where typed keys go: never to a frame that is not on screen."""
        return self._ring.input_owner(self._may_type_into)

    @property
    def editing(self) -> NameEditing:
        """Return the name fields, of which one is open at a time."""
        return self._editing

    @property
    def rooms(self) -> Rooms:
        """Return the Rooms, for what lists them."""
        return self._rooms

    def room_entries(self) -> tuple[RoomEntry, ...]:
        """Return the Rooms for their chips, marking what cannot be seen."""
        return self._rooms.entries(self._is_visible)

    @property
    def rects(self) -> dict[HubScopedKey, Rect]:
        """Return each tile's rect in the current Room from the last sync."""
        return dict(self._rooms.current.area.rects)

    @property
    def is_tiling(self) -> bool:
        """Return whether frames are tiled (else floating, as before)."""
        return self._modes.is_tiling

    @property
    def is_awaiting(self) -> bool:
        """Return whether a frame still to return would take the selection."""
        return self._memory.is_awaiting(self._rooms.current.id)

    def typed(self) -> None:
        """Note that the user typed: the keys stay with the frame that had them."""
        self._user_acted()
        if (owner := self.input_owner) is not None:
            self.unlooked.looked(owner)

    @property
    def unlooked(self) -> Unlooked:
        """Return the frames that carry a dot."""
        return self._rooms.unlooked

    def ask_for_a_look(self, frame: HubScopedKey) -> None:
        """Dot ``frame``, unless the person's input is already there.

        Nothing moves, rises or takes focus. A closed frame gets no dot.
        """
        if frame in (self.selected, self.input_owner):
            return
        if frame in self._rooms or frame in self._memory.docked:
            self.unlooked.mark(frame)

    @property
    def is_full_screen(self) -> bool:
        """Return whether the selected frame fills the region."""
        return self._rooms.current.area.is_full

    def dock_rank(self, frame: HubScopedKey) -> int:
        """Return where a docked ``frame`` sits in the dock, from the left."""
        return self._memory.rank(frame)

    def snapshot(self) -> LayoutSnapshot:
        """Return the arrangement as the layout file keeps it."""
        return self._memory.snapshot()

    def assigned(self, frame: HubScopedKey) -> str:
        """Return the durable placement independently of the visible Room."""
        return self._memory.assigned(frame)

    def restore(self, saved: LayoutSnapshot) -> None:
        """Take a saved arrangement; each frame returns to its place."""
        self._memory.restore(saved)

    def holds(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` is in the Room on screen."""
        return self._rooms.shows(frame)

    def placement(self, frame: HubScopedKey) -> Placement:
        """Return how ``frame`` is placed this pass; another Room's is hidden."""
        return self.placement_in(frame, self._rooms.current)

    def placement_in(self, frame: HubScopedKey, room: Room) -> Placement:
        """Resolve a Room's own selection without visiting it or consuming focus."""
        if frame not in self._rooms or self._rooms.holding(frame) is not room:
            return Placement.hidden()
        return self._modes.placement(frame, self._selected_in(room), room)

    def take_focus_request(
        self,
    ) -> HubScopedKey | None:  # PY-TS-14 OK: absence is the contract
        """Return the frame that should take window focus once, then clear it."""
        request, self._focus_request = self._focus_request, None
        return request

    def take_revealed(self) -> frozenset[HubScopedKey]:
        """Return the frames back on screen since last asked, new ones apart.

        A Room switch, leaving full screen and a lost frame's return all bring
        frames back; none of them may take the keyboard from the selected one.
        """
        visible = frozenset(f for f in self._ring.history if self._is_visible(f))
        revealed, self._seen = visible - self._seen, visible
        return revealed

    # -- what happens to it --------------------------------------------------

    def set_tiling(self, *, on: bool) -> None:
        """Turn tiling on or off; the tiles are kept either way."""
        self._modes.set_tiling(on=on)

    def select(self, frame: HubScopedKey) -> None:
        """Select ``frame`` in its Room; on screen it also takes window focus."""
        if frame not in self._rooms:
            return
        self._select(frame)

    def visit(self, frame: HubScopedKey) -> None:
        """Go to the Room holding ``frame`` and select it: the user asked for it."""
        if frame not in self._rooms:
            return
        self._editing.cancel_name()
        self._switch(self._rooms.holding(frame).number)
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
        if self._is_covered or self._editing.is_naming:
            return
        before = self.selected
        landed = self._ring.is_landing(frame)  # it appeared under the pointer
        if self._ring.pointer_over(
            frame, moved=moved, button_held=button_held, popup_open=popup_open
        ):
            self._user_acted()
            self._look_if(frame, landed=landed)
        if self.selected != before:
            self._focus_request = self.selected

    def sync(
        self,
        on_screen: Sequence[HubScopedKey],
        region: Rect,
        docked: Sequence[HubScopedKey] = (),
        closed: Collection[HubScopedKey] = (),
        successions: Sequence[tuple[HubScopedKey, HubScopedKey]] = (),
    ) -> None:
        """Reconcile with the frames on screen, in arrival order.

        A frame that left (lost, closed, docked) leaves its Room and its space
        goes to its sibling; only a closed one gives up its place. A frame with
        a kept place returns to it and takes no selection, unless it had it. Any
        other that arrived joins the current Room, splitting the selected tile.
        It takes the selection and leaves full screen when it is a terminal, when
        the Room was empty, or when the person brought it back; otherwise it is
        only marked. One sent from a terminal in another Room joins that one.
        ``docked`` is the dock from left to right. Each of ``successions`` pairs
        a superseded frame with its successor.
        """
        self._rooms.fit(region)
        self._ring.next_pass()
        before = self._ring.history
        heirs = frozenset(new for old, new in successions if old == self.selected)
        for frame in closed:
            self._discard(frame)
        live = set(on_screen)
        for gone in [f for f in self._ring.history if f not in live]:
            self._leave(gone, docked=gone in docked)
        was_docked = frozenset(self._memory.docked)
        self._memory.follow_dock(docked, live)
        self.unlooked.undocked(was_docked & live)
        redocked = self._place(on_screen, was_docked, heirs)
        self._floats.keep_shelved({*docked, *redocked})
        self._ring.inherit(before, successions)
        if isinstance(self._port, PlacementSink):
            self._port.reconcile(self._memory)

    def _place(
        self,
        on_screen: Sequence[HubScopedKey],
        was_docked: frozenset[HubScopedKey],
        heirs: frozenset[HubScopedKey],
    ) -> list[HubScopedKey]:
        """Give each frame without a Room one; return those sent back to the dock."""
        redocked: list[HubScopedKey] = []
        for frame in on_screen:
            if frame in self._rooms:
                continue
            if not self._memory.holds(frame):
                undocked = frame in was_docked
                room = self._room_for(frame, undocked=undocked)
                if room is None:
                    self._port.dock(frame)
                    redocked.append(frame)
                    continue
                self._arrive(frame, room, chosen=undocked or frame in heirs)
            elif self._return(frame):
                redocked.append(frame)
        return redocked

    def _leave(self, gone: HubScopedKey, *, docked: bool) -> None:
        """Take a frame off its tile, keeping the place it returns to."""
        self._editing.terminal.forget(gone)
        if docked:
            self._memory.minimize(gone)
            self._floats.shelve(gone)
        else:
            room = self._rooms.holding(gone)
            was_selected = gone == self._selected_in(room)
            self._memory.lose(gone, was_selected=was_selected)
        self._forget(gone)

    def _room_for(self, frame: HubScopedKey, *, undocked: bool) -> Room | None:
        """Return the Room an arriving ``frame`` with no kept place joins."""
        if undocked:  # the user's act: it opens where the user is
            self._memory.moved(frame)
            return self._rooms.current
        if isinstance(self._port, PlacementSink):
            ident = self._port.initial_room(frame)
            if ident is not None:
                return next((r for r in self._rooms.all() if r.id == ident), None)
        return self._rooms.beside(self._port.origin_hosts(frame))

    def apply(self, action: LayoutAction) -> tuple[HubScopedKey, ...]:
        """Do what ``action`` asks; ignore what cannot apply.

        Returns:
            The frames it put in front, back to front.
        """
        self._user_acted()
        if isinstance(action, NameRoom):
            self._editing.open_room_field()
            return ()
        if isinstance(action, RenameTerminal):
            self._editing.open_terminal_field(self.selected)
            return ()
        self._editing.cancel_name()  # anything else asked for cancels the edit
        if isinstance(action, MoveToRoom):
            return self._move(action.number)
        if isinstance(action, SwitchRoom):
            self._switch(action.number)
        else:
            self._apply_to_selected(action)
        return ()

    @property
    def has_floating(self) -> bool:
        """Return whether any frame floats above the current Room's tiles."""
        return any(self._rooms.shows(f) for f in self._floats)

    def tile_all(self) -> None:
        """Tile the current Room's floating frames and leave full screen.

        Each floating frame is tiled as the float toggle does for the selected one.
        """
        self._user_acted()
        self._floats.tile_current(self._rooms, self._ring.history)

    # -- internals -----------------------------------------------------------

    @property
    def _is_covered(self) -> bool:
        """Return whether one frame hides every other one."""
        return self._modes.is_tiling and self._rooms.current.area.is_full

    def _takes_keys(self, frame: HubScopedKey, room: Room) -> bool:
        """Return whether a window nobody asked for still takes the keys.

        A terminal is one the person opened, and an empty Room has no window to
        take them from.
        """
        return self._selected_in(room) is None or self._port.holds_terminal(frame)

    def _look_if(self, frame: HubScopedKey, *, landed: bool) -> None:
        """Count a window that took the keys as it landed as already seen."""
        if landed:
            self.unlooked.looked(frame)

    def _may_type_into(self, frame: HubScopedKey) -> bool:
        """Return whether typed keys may reach ``frame``.

        A window that arrived quietly gets none until it is the selected one.
        """
        if self._ring.is_unchosen(frame) and frame != self.selected:
            return False
        return self._is_visible(frame) and self._port.accepts_keys(frame)

    def _is_visible(self, frame: HubScopedKey) -> bool:
        """Return whether ``frame`` is painted: in this Room and not covered."""
        if self._is_covered:
            return frame == self.selected
        return self._rooms.shows(frame)

    def _user_acted(self) -> None:
        """Let the selection this Room saved lapse: the user has chosen since."""
        self._memory.stop_awaiting(self._rooms.current.id)

    def _selected_in(
        self, room: Room
    ) -> HubScopedKey | None:  # PY-TS-14 OK: an empty Room selects nothing
        return next(
            (f for f in self._ring.history if self._rooms.holding(f) is room), None
        )

    def _switch(self, number: int) -> None:
        if number == self._rooms.current.number:
            return
        self._user_acted()
        self._rooms.switch(number)
        self._focus_request = self.selected

    def _move(self, number: int) -> tuple[HubScopedKey, ...]:
        """Send the selected frame to Room ``number``, behind what it selects.

        Returns:
            The frame sent, then the one that Room selects in front of it.
        """
        frame, source = self.selected, self._rooms.current
        if frame is None or number == source.number:
            return ()
        target = self._rooms.room(number)
        source.area.release_selected(frame)
        if frame not in self._floats:
            target.area.insert(frame, self._ring.history)
        self._ring.defer(frame)
        self._rooms.move(frame, target)
        self._memory.moved(frame)
        self._focus_request = self.selected
        front = self._selected_in(target)
        return (frame,) if front is None else (frame, front)

    def _apply_to_selected(self, action: TileAction) -> None:
        frame = self.selected
        if frame is None or not self._allows(action):
            return
        room = self._rooms.current
        if action is TileAction.CLOSE:
            self._close(frame)
        elif action is TileAction.DOCK_FRAME:
            self._dock(frame)
        elif action is TileAction.TOGGLE_FULLSCREEN:
            room.area.toggle_full()
        elif not room.area.is_full:
            self._arrange(frame, action)

    def _arrange(self, frame: HubScopedKey, action: TileAction) -> None:
        """Move focus, swap, split or float ``frame`` as ``action`` asks."""
        if self._steps.handles(action):
            self._steps.take(frame, action, self._select)
        elif action is TileAction.TOGGLE_SPLIT:
            self._rooms.current.area.toggle_split(frame)
        elif action is TileAction.TOGGLE_FLOAT:
            self._toggle_float(frame)

    def _allows(self, action: TileAction) -> bool:
        """Return whether ``action`` runs now: untiled, only Close and Dock do."""
        leaving = (TileAction.CLOSE, TileAction.DOCK_FRAME)
        return self._modes.is_tiling or action in leaving

    def _select(self, frame: HubScopedKey) -> None:
        room = self._rooms.holding(frame)
        self._memory.stop_awaiting(room.id)  # the user's choice outranks it
        if frame != self._selected_in(room):
            room.area.end_full()
        self._ring.select(frame)
        self.unlooked.looked(frame)
        if room is self._rooms.current:
            self._focus_request = frame

    def _arrive(self, frame: HubScopedKey, room: Room, *, chosen: bool) -> None:
        self._rooms.admit(frame, room)
        if room is not self._rooms.current:
            self._arrive_unseen(frame, room)
            self._ring.defer(frame)
            return
        if not (chosen or self._takes_keys(frame, room)):
            self._arrive_unseen(frame, room)
            self._ring.admit_unchosen(frame)
            return
        self._memory.stop_awaiting(room.id)
        self._ring.select(frame)
        self._seen |= {frame}  # a new window takes the keyboard as it appears
        self._focus_request = frame
        default = self._port.floats_by_default(frame)
        if self._floats.admit(frame, floats_by_default=default):
            room.area.end_full()
            return
        room.area.take_tile(frame, self._ring.history)

    def _arrive_unseen(self, frame: HubScopedKey, room: Room) -> None:
        """Add ``frame`` behind what ``room`` selects, as one not yet seen."""
        default = self._port.floats_by_default(frame)
        if not self._floats.admit(frame, floats_by_default=default):
            room.area.insert(frame, self._ring.history)
        self._rooms.mark(frame)

    def _return(self, frame: HubScopedKey) -> bool:
        """Put ``frame`` back in its place; return whether that is the dock."""
        absent = self._memory.recall(frame)
        if absent.kind == "docked":
            self._port.dock(frame)
            return True
        if frame == self.selected:
            self._focus_request = frame
        return False

    def _discard(self, frame: HubScopedKey) -> None:
        """Forget ``frame``, which was closed: it keeps no place."""
        if frame in self._rooms:
            self._forget(frame)
        self.unlooked.looked(frame)
        self._memory.forget(frame)

    def _forget(self, frame: HubScopedKey) -> None:
        room = self._rooms.holding(frame)
        was_selected = frame == self._selected_in(room)
        if was_selected:
            room.area.release_selected(frame)
        else:
            room.area.remove(frame)
        self._floats.forget(frame)
        self._ring.forget(frame)
        self._rooms.forget(frame)
        if was_selected and room is self._rooms.current:
            self._focus_request = self.selected

    def _close(self, frame: HubScopedKey) -> None:
        if self._port.can_end(frame):
            self._port.end(frame)
            return
        self._dock(frame)

    def _dock(self, frame: HubScopedKey) -> None:
        self._memory.minimize(frame)
        self._port.dock(frame)
        self._floats.shelve(frame)
        self._forget(frame)

    def _toggle_float(self, frame: HubScopedKey) -> None:
        if self._floats.toggle(frame):
            self._rooms.current.area.remove(frame)
            self._focus_request = frame
        else:
            self._rooms.current.area.insert(frame, self._ring.history)
