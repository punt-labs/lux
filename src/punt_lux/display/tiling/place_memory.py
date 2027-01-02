"""PlaceMemory -- where each frame belongs, whether or not it is here."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.tiling.absent_places import AbsentPlaces
from punt_lux.display.tiling.frame_port import PlacementSink
from punt_lux.display.tiling.layout_snapshot import AbsentPlace, LayoutSnapshot
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.wire.model.publication_id import is_publication

if TYPE_CHECKING:
    from collections.abc import Callable, Container, Sequence

    from punt_lux.display.tiling.floating_frames import FloatingFrames
    from punt_lux.display.tiling.focus_ring import FocusRing
    from punt_lux.display.tiling.frame_port import FramePort
    from punt_lux.display.tiling.layout_snapshot import PlaceKind, SavedRoom
    from punt_lux.display.tiling.room import Room
    from punt_lux.display.tiling.rooms import Rooms
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["PlaceMemory"]


@final
class PlaceMemory:
    """Keep the places of frames that are away, and write the whole arrangement.

    A frame that is lost leaves its place behind and takes it back when it
    returns; only a closed one is forgotten.
    """

    _rooms: Rooms
    _absent: AbsentPlaces  # the places kept for frames that are away
    _floats: FloatingFrames
    _ring: FocusRing
    _docked: tuple[HubScopedKey, ...]  # in the dock at the last pass
    _homes: dict[PlaceKey, str]
    _manual: set[PlaceKey]
    _generations: dict[PlaceKey, FrameGeneration]
    _confirmed: Callable[[PlaceKey, tuple[str, bool, bool]], str]
    _dock_order: list[PlaceKey]  # docked frames, here or away, left to right
    # By Room id, the absent frame that takes the selection when it returns.
    _awaited: dict[str, PlaceKey]
    __slots__ = (
        "_absent",
        "_awaited",
        "_confirmed",
        "_dock_order",
        "_docked",
        "_floats",
        "_generations",
        "_homes",
        "_manual",
        "_ring",
        "_rooms",
    )

    def __new__(cls, rooms: Rooms, floats: FloatingFrames, ring: FocusRing) -> Self:
        self = super().__new__(cls)
        self._rooms = rooms
        self._absent = AbsentPlaces()
        self._floats = floats
        self._ring = ring
        self._docked = ()
        self._homes = {}
        self._manual = set()
        self._generations = {}
        self._confirmed = lambda _key, _assignment: ""
        self._dock_order = []
        self._awaited = {}
        return self

    def holds(self, frame: HubScopedKey) -> bool:
        """Return whether a place is kept for ``frame``."""
        return PlaceKey.of(frame) in self._absent

    def returning(self, frame: HubScopedKey, port: FramePort) -> bool:
        """Reject saved placement for a later showing from the same Hub boot."""
        # A report ID already names a single durable publication across boots.
        if is_publication(frame.local) or not isinstance(port, PlacementSink):
            return self.holds(frame)
        generation = port.generation(frame)
        place = PlaceKey.of(frame)
        previous = self._generations.get(place)
        if previous and generation.supersedes(previous):
            self.forget(frame)
        self._generations[place] = generation
        return self.holds(frame)

    def destination(
        self, frame: HubScopedKey, port: FramePort, *, undocked: bool
    ) -> Room | None:
        """Use the current Room for a user undock, or the Hub's initial choice."""
        if undocked:
            self.moved(frame)
            return self._rooms.current
        if isinstance(port, PlacementSink):
            ident = port.initial_room(frame)
            if ident is not None:
                return next((r for r in self._rooms.all() if r.id == ident), None)
        return self._rooms.beside(port.origin_hosts(frame))

    def split_dock(
        self, docked: Sequence[HubScopedKey], previous: frozenset[HubScopedKey]
    ) -> tuple[Sequence[HubScopedKey], tuple[HubScopedKey, ...]]:
        """Separate reports born docked from frames the user just minimized."""
        if not docked or previous == frozenset(docked):
            return docked, ()
        departed = {PlaceKey.of(f) for f in previous.difference(docked)}
        returning: list[HubScopedKey] = []
        kept: list[HubScopedKey] = []
        for frame in docked:
            if self.holds(frame) or PlaceKey.of(frame) in departed:
                returning.append(frame)
            else:
                kept.append(frame)
        return kept, tuple(returning)

    def reconcile(self, returning: tuple[HubScopedKey, ...], port: FramePort) -> bool:
        """Restore visibility before publishing assignments to each Hub."""
        if not isinstance(port, PlacementSink):
            return False
        restored = False
        for frame in returning:
            if frame in self._rooms:
                port.restore(frame)
                restored = True
        port.reconcile(self)
        return restored

    def minimize(self, frame: HubScopedKey) -> None:
        """Remember a panel's assignment before it leaves the visible tiles."""
        self._homes[PlaceKey.of(frame)] = self._rooms.holding(frame).id
        self._hold_rooms()

    def assigned(self, frame: HubScopedKey) -> str:
        """Return the permanent Room id, empty for a never-placed window."""
        if frame in self._rooms:
            return self._rooms.holding(frame).id
        return self._homes.get(PlaceKey.of(frame), "")

    def moved(self, frame: HubScopedKey) -> None:
        """Record a direct user move, including undock."""
        self._manual.add(PlaceKey.of(frame))

    def user_placed(self, frame: HubScopedKey) -> bool:
        """Return whether the user has directed this window's placement."""
        return PlaceKey.of(frame) in self._manual

    def layout_for(self, frame: HubScopedKey, *, docked: bool) -> str:
        """Confirm placement against the file restored by this Display."""
        return self._confirmed(
            PlaceKey.of(frame), (self.assigned(frame), docked, self.user_placed(frame))
        )

    @property
    def docked(self) -> tuple[HubScopedKey, ...]:
        """Return the frames in the dock at the last pass."""
        return self._docked

    def is_awaiting(self, room: str) -> bool:
        """Return whether a frame still away would take ``room``'s selection."""
        return room in self._awaited

    def stop_awaiting(self, room: str) -> None:
        """Let ``room``'s saved selection lapse: it has a newer one."""
        self._awaited.pop(room, None)

    def lose(self, frame: HubScopedKey, *, was_selected: bool) -> None:
        """Keep the place of ``frame``, which is gone but was not closed."""
        room = self._rooms.holding(frame)
        place = PlaceKey.of(frame)
        if was_selected:
            self._awaited.setdefault(room.id, place)
        if frame in self._floats:
            self._keep(AbsentPlace(place, "floating", room.id))
        else:
            room.area.vacate(frame)
            self._keep(AbsentPlace(place, "tiled", room.id))

    def recall(self, frame: HubScopedKey) -> AbsentPlace:
        """Put ``frame`` back where it belongs; return the place it took.

        A docked frame is counted as in the dock; the caller puts it there.

        Raises:
            KeyError: no place is kept for ``frame``.
        """
        absent = self._absent.take(PlaceKey.of(frame))
        self._hold_rooms()
        if absent.kind == "docked":
            self._homes[absent.place] = absent.room
            self._hold_rooms()
            self._floats.shelve_as(frame, floated=absent.floated)
            self._docked = (*self._docked, frame)
            return absent
        room = self._rooms.by_id(absent.room)
        self._rooms.admit(frame, room)
        if absent.kind == "floating":
            self._floats.add(frame)
        else:
            room.area.occupy(absent.place, frame)
            if frame not in room.area:  # its tile is gone from the saved tree
                room.area.insert(frame, self._ring.history)
        if self._awaited.get(room.id) == absent.place:
            self.stop_awaiting(room.id)
            self._ring.select(frame)
        else:
            self._ring.defer(frame)
        return absent

    def rank(self, frame: HubScopedKey) -> int:
        """Return where ``frame`` sits in the dock, from the left.

        One not yet noted there goes to the right end.
        """
        place = PlaceKey.of(frame)
        if place not in self._dock_order:
            return len(self._dock_order)
        return self._dock_order.index(place)

    def forget(self, frame: HubScopedKey) -> None:
        """Give up everything kept for a closed frame."""
        place = PlaceKey.of(frame)
        self._homes.pop(place, None)
        self._docked = tuple(f for f in self._docked if f != frame)
        self._floats.forget_shelved(frame)
        self._manual.discard(place)
        self._absent.drop(place)
        self._hold_rooms()
        self._give_up(place)

    def follow_dock(
        self, docked: Sequence[HubScopedKey], on_screen: Container[HubScopedKey]
    ) -> None:
        """Note what is in the dock now; keep the places of frames lost from it."""
        here = {PlaceKey.of(frame) for frame in docked}
        for frame in self._docked:
            place = PlaceKey.of(frame)
            if place in here or place not in self._dock_order:
                continue
            if frame in on_screen:
                self._dock_order.remove(place)
            else:
                floated = self._floats.shelved_floating(frame)
                rank = self.rank(frame)
                self._keep(
                    AbsentPlace(place, "docked", self.assigned(frame), floated, rank)
                )
            self._homes.pop(place, None)
        self._hold_rooms()
        arriving = [PlaceKey.of(frame) for frame in docked]
        self._dock_order += [p for p in arriving if p not in self._dock_order]
        self._docked = tuple(docked)

    def snapshot(self) -> LayoutSnapshot:
        """Return the arrangement, frames here and away alike."""
        rooms = self._rooms.all()
        here: list[AbsentPlace] = []
        for frame in self._ring.history:
            room = self._rooms.holding(frame)
            kind: PlaceKind = "floating" if frame in self._floats else "tiled"
            here.append(AbsentPlace(PlaceKey.of(frame), kind, room.id))
        for frame in self._docked:
            place = PlaceKey.of(frame)
            floated = self._floats.shelved_floating(frame)
            rank = self.rank(frame)
            here.append(
                AbsentPlace(place, "docked", self.assigned(frame), floated, rank)
            )
        return LayoutSnapshot(
            self._rooms.current.number,
            tuple(self._saved(room) for room in rooms),
            tuple(self._saved_place(p) for p in (*self._absent, *here)),
        )

    def _saved_place(self, absent: AbsentPlace) -> AbsentPlace:
        """Give a docked place its position among the dock's places now."""
        if generation := self._generations.get(absent.place):
            absent = replace(absent, generation=generation)
        if absent.place in self._manual:
            absent = replace(absent, user_placed=True)
        if absent.kind != "docked" or absent.place not in self._dock_order:
            return absent
        return replace(absent, rank=self._dock_order.index(absent.place))

    def restore(self, saved: LayoutSnapshot) -> None:
        """Take a saved arrangement, every frame in it away."""
        saved = saved.permanent_ids()
        self._confirmed = saved.confirmed
        for entry in saved.rooms:
            room = self._rooms.adopt(entry)
            for chosen in entry.selected[:1]:
                self._awaited[room.id] = chosen
        docked = sorted(
            (p for p in saved.places if p.kind == "docked"), key=lambda p: p.rank
        )
        self._dock_order = [p.place for p in docked]
        for place in saved.places:
            if place.generation.boot:
                self._generations[place.place] = place.generation
            if place.user_placed:
                self._manual.add(place.place)
            self._keep(place)
        self._rooms.switch(saved.current)

    def _keep(self, absent: AbsentPlace) -> None:
        dropped_places = self._absent.keep(absent)
        self._hold_rooms()
        for dropped in dropped_places:
            self._manual.discard(dropped.place)
            self._give_up(dropped.place)

    def _hold_rooms(self) -> None:
        """Tell the Rooms which of them a frame away has its place in."""
        self._rooms.hold(
            frozenset(self._homes.values()).union(a.room for a in self._absent)
        )

    def _give_up(self, place: PlaceKey) -> None:
        """Take ``place`` out of the trees, the dock and the Rooms' selections."""
        self._generations.pop(place, None)
        for room in self._rooms.all():
            room.area.give_up(place)
            if self._awaited.get(room.id) == place:
                self.stop_awaiting(room.id)
        if place in self._dock_order:
            self._dock_order.remove(place)

    def _saved(self, room: Room) -> SavedRoom:
        if (awaited := self._awaited.get(room.id)) is not None:
            selected: tuple[PlaceKey, ...] = (awaited,)
        else:
            selected = tuple(
                PlaceKey.of(f)
                for f in self._ring.history
                if self._rooms.holding(f) is room
            )[:1]
        return room.saved(selected)
