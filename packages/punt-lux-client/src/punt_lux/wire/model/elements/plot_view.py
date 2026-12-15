"""PlotView — how a plot is framed: its size, its two axes, and whether they move."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field, replace
from typing import final

from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.patch_field import PatchField
from punt_lux.wire.model.elements.plot_axis import PlotAxis
from punt_lux.wire.model.elements.plot_interaction import (
    InteractionMode,
    PlotInteraction,
)

__all__ = ["PlotView"]


@final
@dataclass(frozen=True, slots=True)
class PlotView:
    """The framing policy of a plot, separate from the series it draws.

    ``width`` and ``height`` are in pixels (a ``width`` of ``-1`` fills the
    available width). The wire form is five optional sibling keys of the plot
    (``width``, ``height``, ``x_axis``, ``y_axis``, ``interaction``), so
    ``PlotElement`` carries one ``PlotView`` instead of five loose fields.
    """

    x_axis: PlotAxis = field(default_factory=PlotAxis)
    y_axis: PlotAxis = field(default_factory=PlotAxis)
    interaction: InteractionMode = "interactive"
    width: float = -1.0
    height: float = 300.0

    @property
    def is_static(self) -> bool:
        """Return whether the chart is a fixed picture that ignores drag and scroll."""
        return self.interaction == "static"

    def with_x_axis(self, raw: object) -> PlotView:
        """Return a view whose x axis is decoded from ``raw`` (a patch value)."""
        return replace(self, x_axis=PlotAxis.from_wire(raw, "x_axis"))

    def with_y_axis(self, raw: object) -> PlotView:
        """Return a view whose y axis is decoded from ``raw`` (a patch value)."""
        return replace(self, y_axis=PlotAxis.from_wire(raw, "y_axis"))

    def with_interaction(self, raw: object) -> PlotView:
        """Return a view with the interaction mode decoded from ``raw``."""
        return replace(self, interaction=PlotInteraction.require(raw))

    def with_width(self, raw: object) -> PlotView:
        """Return a view with the width decoded from ``raw`` (a patch value)."""
        return replace(self, width=PatchField("width").as_number(raw))

    def with_height(self, raw: object) -> PlotView:
        """Return a view with the height decoded from ``raw`` (a patch value)."""
        return replace(self, height=PatchField("height").as_number(raw))

    def to_dict(self) -> dict[str, object]:
        """Return the wire keys this view contributes to its plot."""
        return {
            "width": self.width,
            "height": self.height,
            "x_axis": self.x_axis.to_dict(),
            "y_axis": self.y_axis.to_dict(),
            "interaction": self.interaction,
        }

    @classmethod
    def from_wire(cls, raw: Mapping[str, object]) -> PlotView:
        """Decode the framing keys of a plot mapping; absent keys take defaults."""
        plot = raw
        ctx = ElementWireContext.for_kind("plot")
        return cls(
            width=ctx.optional_number(plot, "width", default=-1.0),
            height=ctx.optional_number(plot, "height", default=300.0),
            x_axis=PlotAxis.from_wire(plot.get("x_axis", {}), "x_axis"),
            y_axis=PlotAxis.from_wire(plot.get("y_axis", {}), "y_axis"),
            interaction=PlotInteraction.require(plot.get("interaction", "interactive")),
        )
