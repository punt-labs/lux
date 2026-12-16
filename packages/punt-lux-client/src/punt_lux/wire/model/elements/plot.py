"""PlotElement — a display-only 2D chart on the Element ABC.

ABC subclass with keyword-only ``__new__``. Sentinel defaults on
``renderer_factory`` and ``emit`` (shared through ``abc_di_defaults``) keep
direct construction compiling; the Display binds the real factory in its
post-receive rebind. A plot is a leaf: its ``series`` are a typed ``PlotSeries``
value family (no more ``list[dict]``), not child elements, so it overrides none
of the render-template hooks and its children walk is empty.

Validation is split by the kind of fault it guards, closing the named defect
that a malformed series raised through the render loop and took the display
down. A type fault — a non-string label or a non-numeric coordinate — is
rejected at the wire boundary by ``PlotSeries.decode_all`` (PY-EH-1), before any
PlotElement exists. The one invariant a typed series can still hold — ``x`` and
``y`` of unequal length — is a semantic fault ``validate`` reports, so every
ragged series in a tree surfaces at once. The renderer keeps its own label
``TypeError`` guard as defense-in-depth.

The codec body lives in ``plot_codec.py``; ``to_dict`` and ``from_dict`` remain
short delegators so the ``wire.model.element.Element`` Protocol stays satisfied.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, cast

from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.patch_field import PatchField
from punt_lux.wire.model.elements.plot_axis import PlotAxis
from punt_lux.wire.model.elements.plot_codec import JsonPlotDecoder, JsonPlotEncoder
from punt_lux.wire.model.elements.plot_series import PlotSeries
from punt_lux.wire.model.elements.plot_view import InteractionMode, PlotView
from punt_lux.wire.model.validation import ValidationError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.renderer import Emit, RendererFactory

_DEFAULT_VIEW = PlotView()

__all__ = ["PlotElement"]


class PlotElement(Element):
    """Plot one or more line, scatter, or bar series in two dimensions.

    PY-TS-14 OK: ``tooltip`` stays ``str | None`` — absence is the documented
    contract for no tooltip. ``title``/``x_label``/``y_label`` are total ``str``
    (default ``""``), ``view`` a total value (size, axes, interaction), and
    ``series`` a total tuple, so none needs an Optional.
    """

    _id: str
    _title: str
    _x_label: str
    _y_label: str
    _view: PlotView
    _series: tuple[PlotSeries, ...]
    _tooltip: str | None
    _kind: Literal["plot"]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory = RAISING_FACTORY,
        emit: Emit = NO_EMIT,
        id: str,
        title: str = "",
        x_label: str = "",
        y_label: str = "",
        width: float = _DEFAULT_VIEW.width,
        height: float = _DEFAULT_VIEW.height,
        x_axis: PlotAxis = _DEFAULT_VIEW.x_axis,
        y_axis: PlotAxis = _DEFAULT_VIEW.y_axis,
        interaction: InteractionMode = _DEFAULT_VIEW.interaction,
        series: tuple[PlotSeries, ...] = (),
        tooltip: str | None = None,
    ) -> Self:
        if not id:
            msg = f"plot element 'id' must be a non-empty string, not {id!r}"
            raise ValueError(msg)
        self = super().__new__(cls, renderer_factory=renderer_factory, emit=emit)
        self._id = id
        self._title = title
        self._x_label = x_label
        self._y_label = y_label
        self._view = PlotView(
            x_axis=x_axis,
            y_axis=y_axis,
            interaction=interaction,
            width=width,
            height=height,
        )
        self._series = series
        self._tooltip = tooltip
        self._kind = "plot"
        return self

    @property
    def id(self) -> str:
        """Return the element's stable identity within its enclosing Scene."""
        return self._id

    @property
    def kind(self) -> Literal["plot"]:
        """Return the wire discriminator — always ``"plot"``."""
        return self._kind

    @property
    def title(self) -> str:
        """Return the plot's title, or ``""`` for no title."""
        return self._title

    @property
    def x_label(self) -> str:
        """Return the x-axis label, or ``""`` for none."""
        return self._x_label

    @property
    def y_label(self) -> str:
        """Return the y-axis label, or ``""`` for none."""
        return self._y_label

    @property
    def view(self) -> PlotView:
        """Return the framing: axes and static-versus-interactive mode."""
        return self._view

    @property
    def series(self) -> tuple[PlotSeries, ...]:
        """Return the data series, each a typed ``PlotSeries`` value."""
        return self._series

    @property
    def tooltip(self) -> str | None:
        """Return the hover-tooltip text, or ``None`` for no tooltip."""
        return self._tooltip

    def validate(self) -> tuple[ValidationError, ...]:
        """Return one error per series that is ragged or contradicts the axes.

        A ragged series (``x`` and ``y`` of unequal length) is the malformation a
        typed ``PlotSeries`` can still carry; the view adds category-count,
        slot-index and whole-number faults. Every offending series is reported so
        the agent fixes them all at once, and none reaches the renderer.
        """
        return tuple(
            ValidationError(self._id, self._kind, message)
            for message in self._view.problems(self._series)
        )

    def _set_title(self, value: object) -> None:
        """Replace the title (used by ``Element.apply_patch``)."""
        self._title = PatchField("title").as_str(value)

    def _set_x_label(self, value: object) -> None:
        """Replace the x-axis label (used by ``Element.apply_patch``)."""
        self._x_label = PatchField("x_label").as_str(value)

    def _set_y_label(self, value: object) -> None:
        """Replace the y-axis label (used by ``Element.apply_patch``)."""
        self._y_label = PatchField("y_label").as_str(value)

    def _set_width(self, value: object) -> None:
        """Replace the width (used by ``Element.apply_patch``)."""
        self._view = self._view.with_width(value)

    def _set_height(self, value: object) -> None:
        """Replace the height (used by ``Element.apply_patch``)."""
        self._view = self._view.with_height(value)

    def _set_x_axis(self, value: object) -> None:
        """Replace the x axis (used by ``Element.apply_patch``)."""
        self._view = self._view.with_x_axis(value)

    def _set_y_axis(self, value: object) -> None:
        """Replace the y axis (used by ``Element.apply_patch``)."""
        self._view = self._view.with_y_axis(value)

    def _set_interaction(self, value: object) -> None:
        """Replace the interaction mode (used by ``Element.apply_patch``)."""
        self._view = self._view.with_interaction(value)

    def _set_series(self, value: object) -> None:
        """Replace the series, rejecting a malformed one (``Element.apply_patch``)."""
        self._series = PlotSeries.decode_all(value, "series")

    def _set_tooltip(self, value: object) -> None:
        """Replace the tooltip text (used by ``Element.apply_patch``)."""
        self._tooltip = PatchField("tooltip").as_optional_str(value)

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire representation."""
        return JsonPlotEncoder().encode(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> Self:
        """Construct a PlotElement from a JSON-decoded mapping."""
        decoder = JsonPlotDecoder(
            renderer_factory=RAISING_FACTORY, emit=NO_EMIT, element_cls=cls
        )
        # ``element_cls=cls`` guarantees the concrete subtype; the decoder's
        # annotation is the supertype, so narrow to ``Self`` for the Protocol.
        return cast("Self", decoder.decode(d))

    def resolved_props(self) -> Mapping[str, object]:
        """Return the full resolved state, including defaulted fields."""
        return {
            "title": self._title,
            "x_label": self._x_label,
            "y_label": self._y_label,
            **self._view.to_dict(),
            "series": [series.to_dict() for series in self._series],
            "tooltip": self._tooltip,
        }
