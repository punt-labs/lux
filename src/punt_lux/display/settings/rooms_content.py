"""RoomsContent -- everything rooms.json keeps: the layout and where floats sat."""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import TYPE_CHECKING, ClassVar, Self, final

from punt_lux.display.tiling.json_shape import JsonShape
from punt_lux.display.tiling.layout_snapshot import LayoutSnapshot
from punt_lux.display.tiling.place_key import PlaceKey
from punt_lux.wire.model.geometry import Rect

if TYPE_CHECKING:
    from collections.abc import Mapping

__all__ = ["RoomsContent"]


@final
@dataclass(frozen=True, slots=True)
class RoomsContent:
    """The arrangement, the floating frames' rects and levels, and whose size stands.

    A frame in ``hand_sized`` was sized by the user. One in ``outdated`` was sized
    by its content in another font, and is fitted again when it is next shown.
    """

    VERSION: ClassVar[int] = 1

    layout: LayoutSnapshot = field(default_factory=lambda: LayoutSnapshot(1, (), ()))
    windows: dict[PlaceKey, Rect] = field(default_factory=dict[PlaceKey, Rect])
    hand_sized: frozenset[PlaceKey] = frozenset()
    outdated: frozenset[PlaceKey] = frozenset()
    stacking: tuple[PlaceKey, ...] = ()  # the floating frames, back to front

    @property
    def covered(self) -> frozenset[PlaceKey]:
        """Return the frames whose rect is exactly that of another in their Room.

        Frames once docked together as tabs were saved so. Opened as windows of
        their own they would hide each other, so all but the newest need another place.
        A minimized frame is in no Room, and may be restored to any.
        """
        rooms = {p.place: p.room for p in self.layout.places}
        taken: dict[Rect, set[str]] = {}
        covered: set[PlaceKey] = set()
        for place, rect in reversed(self.windows.items()):
            room, others = rooms.get(place, ""), taken.setdefault(rect, set())
            if others and (not room or {room, ""} & others):
                covered.add(place)
            others.add(room)
        return frozenset(covered)

    def to_dict(self) -> dict[str, object]:
        """Return the file's form."""
        return {
            "version": self.VERSION,
            **self.layout.to_dict(),
            "windows": [
                [place.to_wire(), [r.x, r.y, r.width, r.height]]
                for place, r in self.windows.items()
            ],
            "hand_sized": sorted(place.to_wire() for place in self.hand_sized),
            "outdated": sorted(place.to_wire() for place in self.outdated),
            "stacking": [place.to_wire() for place in self.stacking],
        }

    def over(self, on_disk: Mapping[str, object]) -> dict[str, object]:
        """Return the file's form laid over on_disk, keeping keys not known here.

        on_disk is empty, or a layout :meth:`from_dict` accepts. A Room's own
        unknown keys follow it by its id.
        """
        mine = self.to_dict()
        listed = JsonShape.items(on_disk.get("rooms", []))
        was = {e["id"]: e for e in map(JsonShape.mapping, listed)}
        trees = JsonShape.mapping(on_disk.get("layout", {}))
        return {
            **on_disk,
            **mine,
            "rooms": [
                {**was.get(room.id, {}), **room.to_dict()} for room in self.layout.rooms
            ],
            "layout": {
                ident: {
                    **JsonShape.mapping(trees.get(ident, {})),
                    **JsonShape.mapping(entry),
                }
                for ident, entry in JsonShape.mapping(mine["layout"]).items()
            },
        }

    @classmethod
    def from_dict(cls, raw: object) -> Self:
        """Read what :meth:`to_dict` wrote.

        Raises:
            ValueError: ``raw`` is not a saved layout.
        """
        cls._require_version(JsonShape.mapping(raw).get("version"))
        layout = LayoutSnapshot.from_dict(raw)
        match JsonShape.mapping(raw):
            case {"windows": windows, "hand_sized": sized}:
                return cls(
                    layout,
                    dict(cls._window(entry) for entry in JsonShape.items(windows)),
                    cls._places(sized),
                    # A file from before a font could change has none.
                    cls._places(JsonShape.mapping(raw).get("outdated", [])),
                    # A file from before levels were kept has none.
                    cls._levels(JsonShape.mapping(raw).get("stacking", [])),
                )
            case _:
                msg = "a saved layout without its windows"
                raise ValueError(msg)

    @classmethod
    def _require_version(cls, version: object) -> None:
        """Refuse a file written in a form this code does not know.

        Raises:
            ValueError: version is not a whole number up to :attr:`VERSION`.
        """
        if type(version) is not int or version > cls.VERSION:
            msg = f"cannot read layout version {version!r}"
            raise ValueError(msg)

    @staticmethod
    def _places(raw: object) -> frozenset[PlaceKey]:
        return frozenset(PlaceKey.from_wire(p) for p in JsonShape.items(raw))

    @staticmethod
    def _levels(raw: object) -> tuple[PlaceKey, ...]:
        return tuple(map(PlaceKey.from_wire, JsonShape.items(raw)))

    @staticmethod
    def _window(raw: object) -> tuple[PlaceKey, Rect]:
        match JsonShape.items(raw):
            case [place, rect]:
                match JsonShape.items(rect):
                    case [
                        int() | float() as x,
                        int() | float() as y,
                        int() | float() as w,
                        int() | float() as h,
                    ]:
                        return PlaceKey.from_wire(place), Rect(x, y, w, h)
                    case _:
                        pass
            case _:
                pass
        msg = f"not a window's place: {raw!r}"
        raise ValueError(msg)
