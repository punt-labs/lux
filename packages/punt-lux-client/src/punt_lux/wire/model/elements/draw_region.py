"""Named, nonoverlapping click targets in canvas-local coordinates."""

from __future__ import annotations

from collections.abc import Mapping
from typing import Self, cast, final

from punt_lux.wire.model.elements.draw_values import Point2
from punt_lux.wire.model.elements.draw_wire import WireContext

__all__ = ["DrawRegion"]


@final
class DrawRegion:
    """A rectangle with inclusive top-left and exclusive bottom-right edges."""

    __slots__ = ("_high", "_id", "_low")
    _id: str
    _low: Point2
    _high: Point2

    def __new__(cls, name: str, low: Point2, high: Point2) -> Self:
        ctx = WireContext("draw region")
        if not name.strip() or len(name) > 128 or not name.isprintable():
            raise ctx.field_error("id", "1 to 128 printable characters", name)
        self = super().__new__(cls)
        self._id = name
        self._low = low
        self._high = high
        return self

    def __getnewargs__(self) -> tuple[str, Point2, Point2]:
        """Supply constructor arguments for the Hub's snapshot deep copy."""
        return self._id, self._low, self._high

    @property
    def id(self) -> str:
        """Return the value sent to the canvas's selection handler."""
        return self._id

    @property
    def origin(self) -> Point2:
        """Return the top-left corner in logical pixels."""
        return self._low

    @property
    def size(self) -> Point2:
        """Return the positive horizontal and vertical extents."""
        return Point2(self._high.x - self._low.x, self._high.y - self._low.y)

    def fits(self, width: int, height: int) -> bool:
        """Require a nonempty region entirely inside the canvas."""
        return (
            0 <= self._low.x < self._high.x <= width
            and 0 <= self._low.y < self._high.y <= height
            and min(self.size.x, self.size.y) >= 1.0
        )

    def overlaps(self, other: DrawRegion) -> bool:
        """Allow touching edges, but never two choices at the same point."""
        return (
            self._low.x < other._high.x
            and other._low.x < self._high.x
            and self._low.y < other._high.y
            and other._low.y < self._high.y
        )

    def to_dict(self) -> dict[str, object]:
        """Encode without leaking renderer state."""
        return {"id": self._id, "min": self._low.to_list(), "max": self._high.to_list()}

    @classmethod
    def decode_all(cls, value: object) -> tuple[DrawRegion, ...]:
        """Bound the pairwise overlap check before decoding any rectangles."""
        ctx = WireContext("draw regions")
        items = ctx.require_sequence(value, "regions")
        if len(items) > 256:
            raise ctx.refusal("draw takes at most 256 regions")
        return tuple(
            cls._decode(raw, WireContext(f"draw region [{i}]"))
            for i, raw in enumerate(items)
        )

    @staticmethod
    def require_disjoint(regions: tuple[DrawRegion, ...]) -> None:
        """Validate both direct construction and decoded or patched maps."""
        ctx = WireContext("draw regions")
        if len(regions) > 256:
            raise ctx.refusal("draw takes at most 256 regions")
        for i, region in enumerate(regions):
            if any(
                region.id == prior.id or region.overlaps(prior) for prior in regions[:i]
            ):
                raise ctx.refusal("draw regions must be disjoint and have unique IDs")

    @classmethod
    def _decode(cls, raw: object, ctx: WireContext) -> Self:
        if not isinstance(raw, Mapping):
            raise ctx.field_error("region", "a mapping", raw)
        data = cast("Mapping[str,object]", raw)
        name = ctx.require_string(ctx.require_field(data, "id"), "id")
        low = Point2.from_wire(ctx.require_field(data, "min"), ctx=ctx, field="min")
        high = Point2.from_wire(ctx.require_field(data, "max"), ctx=ctx, field="max")
        return cls(name, low, high)
