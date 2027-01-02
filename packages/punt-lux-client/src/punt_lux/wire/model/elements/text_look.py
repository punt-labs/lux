"""``TextLook`` — how a text element looks, apart from what it says."""

from __future__ import annotations

from dataclasses import asdict, dataclass, replace
from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.elements.patch_field import PatchField

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.element_wire import ElementWireContext

__all__ = ["TextLook"]


@dataclass(frozen=True, slots=True)
class TextLook:
    """The wire fields a text element adds to ``content``."""

    # Absent is the default style; any string is accepted for snapshot parity.
    style: str | None = None
    tooltip: str | None = None  # absent: no tooltip
    color: str = ""  # empty: the renderer's own colour
    elide: bool = False  # one line, shortened from its start

    @classmethod
    def from_wire(cls, ctx: ElementWireContext, raw: Mapping[str, object]) -> Self:
        """Decode the look fields of an element mapping."""
        # The wire accepts an explicit ``{"color": null}`` as no override.
        color = ctx.optional_nullable_str(raw, "color")
        return cls(
            style=ctx.optional_nullable_str(raw, "style"),
            tooltip=ctx.optional_nullable_str(raw, "tooltip"),
            color=color if color is not None else "",
            elide=ctx.optional_bool(raw, "elide", default=False),
        )

    def to_wire(self) -> dict[str, object]:
        """Return the wire fields, ``None`` for each one to leave out."""
        return {
            "style": self.style,
            "tooltip": self.tooltip,
            "color": self.color or None,
            "elide": self.elide or None,
        }

    def resolved(self) -> dict[str, object]:
        """Return every field including the defaulted ones, for introspection."""
        return asdict(self)

    def with_style(self, value: object) -> Self:
        """Return this look with the style replaced; ``None`` clears it."""
        return replace(self, style=PatchField("style").as_optional_str(value))

    def with_tooltip(self, value: object) -> Self:
        """Return this look with the tooltip replaced; ``None`` clears it."""
        return replace(self, tooltip=PatchField("tooltip").as_optional_str(value))

    def with_color(self, value: object) -> Self:
        """Return this look with the colour replaced; ``None`` clears it."""
        color = "" if value is None else PatchField("color").as_str(value)
        return replace(self, color=color)

    def with_elide(self, value: object) -> Self:
        """Return this look with eliding switched."""
        return replace(self, elide=PatchField("elide").as_bool(value))
