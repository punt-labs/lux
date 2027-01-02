"""LayoutSnapshot -- the whole arrangement as a value the layout file holds.

What a Room is (id, number, name) is written apart from where its tiles sit, which is
keyed by the id.
"""

from __future__ import annotations

import re
from collections.abc import Callable
from dataclasses import dataclass, field, replace
from typing import ClassVar, Literal, Self, final
from uuid import uuid4

from punt_lux.display.tiling.json_shape import JsonShape
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.display.tiling.room_name import RoomName
from punt_lux.display.tiling.split_nodes import Node
from punt_lux.wire.model.frame_generation import FrameGeneration

__all__ = ["AbsentPlace", "LayoutSnapshot", "PlaceKind", "SavedRoom"]

type PlaceKind = Literal["tiled", "floating", "docked"]


@final
@dataclass(frozen=True, slots=True)
class AbsentPlace:
    """Where one frame belongs: its tile, its floating window or the dock."""

    place: PlaceKey
    kind: PlaceKind
    room: str  # durable assignment; empty for a window never placed
    floated: bool = False  # a docked frame's: did it float before?
    rank: int = 0  # a docked frame's position in the dock
    user_placed: bool = False
    generation: FrameGeneration = field(default_factory=FrameGeneration.never_shown)

    def belongs_to(self, ids: set[str]) -> bool:
        """Allow only a known Room or an unassigned dock entry."""
        return self.room in ids or (not self.room and self.kind == "docked")

    def to_dict(self) -> dict[str, object]:
        """Return the file's form."""
        return {
            "frame": self.place.to_wire(),
            "kind": self.kind,
            "room": self.room,
            "floated": self.floated,
            "rank": self.rank,
            **({"user_placed": True} if self.user_placed else {}),
            **(
                {"generation": self.generation.model_dump()}
                if self.generation.boot
                else {}
            ),
        }

    @classmethod
    def from_dict(cls, raw: object) -> Self:
        """Read what :meth:`to_dict` wrote.

        Raises:
            ValueError: ``raw`` is not a saved place.
        """
        match JsonShape.mapping(raw):
            case {
                "frame": frame,
                "kind": str(word),
                "room": str(room),
                "floated": bool(floated),
                "rank": int(rank),
            }:
                place = PlaceKey.from_wire(frame)
                data = JsonShape.mapping(raw)
                manual = data.get("user_placed") is True
                generation = (
                    FrameGeneration.from_wire(data["generation"])
                    if "generation" in data
                    else FrameGeneration.never_shown()
                )
                return cls(
                    place, cls._kind(word), room, floated, rank, manual, generation
                )
            case _:
                msg = f"not a frame's place: {raw!r}"
                raise ValueError(msg)

    @staticmethod
    def _kind(word: str) -> PlaceKind:
        match word:
            case "tiled" | "floating" | "docked":
                return word
            case _:
                msg = f"not a kind of place: {word!r}"
                raise ValueError(msg)


@final
@dataclass(frozen=True, slots=True)
class SavedRoom:
    """One Room: its id and number, the frame it had selected and its tiles."""

    MAX_NUMBER: ClassVar[int] = 10  # Rooms are numbered from 1 to this

    id: str
    number: int
    selected: tuple[PlaceKey, ...]  # none, or the one
    tiles: dict[str, object] | None  # PY-TS-14 OK: None is an empty tree on the wire
    name: RoomName = field(default_factory=RoomName)

    def to_dict(self) -> dict[str, object]:
        """Return what the Room is, without its tiles."""
        return {"id": self.id, "number": self.number, "name": self.name.text}

    @classmethod
    def from_parts(cls, room: object, layout: object) -> Self:
        """Read a Room from what it is and where its tiles sit.

        Raises:
            ValueError: either part is not what was written.
        """
        match JsonShape.mapping(room), JsonShape.mapping(layout):
            case (
                {"id": str(ident), "number": int(number)},
                {"selected": selected, "tiles": tiles},
            ) if 1 <= number <= SavedRoom.MAX_NUMBER:
                Node.from_wire(tiles)  # a bad tree is refused here, not on restore
                name = JsonShape.mapping(room).get("name", "")
                if not isinstance(name, str):
                    msg = f"not a room's name: {name!r}"
                    raise ValueError(msg)
                return cls(
                    ident,
                    number,
                    tuple(PlaceKey.from_wire(p) for p in JsonShape.items(selected)),
                    None if tiles is None else JsonShape.mapping(tiles),
                    RoomName(name),
                )
            case _:
                msg = f"not a room: {room!r} with {layout!r}"
                raise ValueError(msg)


@final
@dataclass(frozen=True, slots=True)
class LayoutSnapshot:
    """The Rooms, the one on screen, and every frame's place."""

    current: int
    rooms: tuple[SavedRoom, ...]
    places: tuple[AbsentPlace, ...]  # oldest first
    # This callback is supplied by the file reader, never deserialized.
    confirmed: Callable[[PlaceKey, tuple[str, bool, bool]], str] = field(
        default=lambda _place, _assignment: "", compare=False, repr=False
    )

    def to_dict(self) -> dict[str, object]:
        """Return the file's form."""
        return {
            "current": self.current,
            "rooms": [room.to_dict() for room in self.rooms],
            "layout": {
                room.id: {
                    "selected": [p.to_wire() for p in room.selected],
                    "tiles": room.tiles,
                }
                for room in self.rooms
            },
            "places": [place.to_dict() for place in self.places],
        }

    @classmethod
    def from_dict(cls, raw: object) -> Self:
        """Read what :meth:`to_dict` wrote.

        Raises:
            ValueError: ``raw`` is not a saved layout.
        """
        match JsonShape.mapping(raw):
            case {
                "current": int(current),
                "rooms": rooms,
                "layout": layout,
                "places": places,
            }:
                by_id = JsonShape.mapping(layout)
                saved = cls(
                    current,
                    tuple(
                        SavedRoom.from_parts(room, by_id.get(cls._id_of(room)))
                        for room in JsonShape.items(rooms)
                    ),
                    tuple(AbsentPlace.from_dict(p) for p in JsonShape.items(places)),
                )
                saved._require_known_rooms()
                return saved
            case _:
                msg = "not a saved layout"
                raise ValueError(msg)

    def permanent_ids(self) -> Self:
        """Issue permanent IDs once for legacy labels and migrate their references."""
        migrated = {
            r.id: uuid4().hex
            for r in self.rooms
            if not re.fullmatch("[a-f0-9]{32}", r.id)
        }
        if not migrated:
            return self
        return replace(
            self,
            rooms=tuple(replace(r, id=migrated.get(r.id, r.id)) for r in self.rooms),
            places=tuple(
                replace(p, room=migrated.get(p.room, p.room)) for p in self.places
            ),
        )

    @property
    def ambiguous(self) -> bool:
        """Return whether more than one window claims a durable placement key."""
        return len({p.place for p in self.places}) != len(self.places)

    def _require_known_rooms(self) -> None:
        """Refuse a current Room that cannot be, or a place in a Room not saved.

        Raises:
            ValueError: either is found.
        """
        ids = {room.id for room in self.rooms}
        self._require_unique(ids)
        lost = [p for p in self.places if not p.belongs_to(ids)]
        if lost or not 1 <= self.current <= SavedRoom.MAX_NUMBER:
            msg = f"no such room: current {self.current}, places {lost!r}"
            raise ValueError(msg)

    def _require_unique(self, ids: set[str]) -> None:
        if self.ambiguous:
            raise ValueError("duplicate placement key")
        numbers = {room.number for room in self.rooms}
        if "" in ids or len(ids) != len(self.rooms) or len(numbers) != len(self.rooms):
            raise ValueError("empty or duplicate room identity or number")

    @staticmethod
    def _id_of(room: object) -> str:
        match room:
            case {"id": str(ident)}:
                return ident
            case _:
                msg = f"a room without an id: {room!r}"
                raise ValueError(msg)
