"""DrawElement — a 2D canvas with optional named hit regions.

ABC subclass with keyword-only ``__new__``. Sentinel defaults on
``renderer_factory`` and ``emit`` (shared through ``abc_di_defaults``) keep
direct construction compiling; the Display binds the real factory in its
post-receive rebind. A draw canvas is a leaf: its ``commands`` are a typed
``DrawCommand`` value family (no more ``list[dict]``), not child elements, so it
overrides none of the render-template hooks and its children walk is empty.

Command well-formedness is a wire-boundary concern: ``DrawCommandDecoder`` (via
``decode_all``) raises ``ValueError`` on a malformed command — a non-mapping
entry, an unknown ``cmd``, or a bad coordinate — before any DrawElement exists.
Region bounds are checked against the final size, including after a patch.

The codec body lives in ``draw_codec.py``; ``to_dict`` and ``from_dict`` remain
short delegators so the ``wire.model.element.Element`` Protocol stays satisfied.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, cast

from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.draw_canvas import DrawAlign, DrawCanvas
from punt_lux.wire.model.elements.draw_codec import JsonDrawDecoder, JsonDrawEncoder
from punt_lux.wire.model.elements.draw_decoder import DrawCommandDecoder
from punt_lux.wire.model.elements.draw_region import DrawRegion
from punt_lux.wire.model.elements.draw_selection import DrawSelection
from punt_lux.wire.model.elements.patch_field import PatchField
from punt_lux.wire.model.elements.value_change_handlers import (
    RecordPickOnClick,
    build_standalone_value_handler_decoder,
)
from punt_lux.wire.model.raising_publish_sink import RaisingPublishSink

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.draw_command_kind import DrawCommand
    from punt_lux.wire.model.elements.draw_marks import DrawMarks
    from punt_lux.wire.model.ids import ClientId, SceneId
    from punt_lux.wire.model.interaction import ValueChanged
    from punt_lux.wire.model.remote_dispatch_spec import RemoteDispatchSpec
    from punt_lux.wire.model.renderer import Emit, RendererFactory
    from punt_lux.wire.model.validation import ValidationError

__all__ = ["DrawElement"]


class DrawElement(Element):
    """Paint a 2D canvas using a sequence of ``DrawCommand`` values.

    Leave ``bg_color`` unset to use the renderer's default background and
    ``tooltip`` unset to omit the hover text. The dimensions are in pixels.
    ``align`` places a canvas that is narrower than the cell it is shown in.
    A click on a drawing with a ``pick_mark`` records the region in ``picked``
    before any declared handler runs.
    """

    _id: str
    _canvas: DrawCanvas
    _commands: tuple[DrawCommand, ...]
    _selection: DrawSelection
    _tooltip: str | None
    _kind: Literal["draw"]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory = RAISING_FACTORY,
        emit: Emit = NO_EMIT,
        id: str,
        width: int = 400,
        height: int = 300,
        bg_color: str | None = None,
        commands: tuple[DrawCommand, ...] = (),
        tooltip: str | None = None,
        regions: tuple[DrawRegion, ...] = (),
        region_revision: int = 0,
        align: DrawAlign = "left",
        marks: DrawMarks | None = None,  # absent: a drawing with no marks
    ) -> Self:
        self = super().__new__(cls, renderer_factory=renderer_factory, emit=emit)
        self._id = id
        self._canvas = DrawCanvas(width, height, bg_color, align)
        self._commands = commands
        self._selection = DrawSelection(
            id, regions, marks=marks, revision=region_revision
        )
        self._tooltip = tooltip
        self._kind = "draw"
        self._bind_pick_handler()
        return self

    @property
    def id(self) -> str:
        """Return the element's stable identity within its enclosing Scene."""
        return self._id

    @property
    def kind(self) -> Literal["draw"]:
        """Return the wire discriminator — always ``"draw"``."""
        return self._kind

    @property
    def width(self) -> int:
        """Return the canvas width in pixels."""
        return self._canvas.width

    @property
    def height(self) -> int:
        """Return the canvas height in pixels."""
        return self._canvas.height

    @property
    def bg_color(self) -> str | None:
        """Return the background fill color, or ``None`` for no fill."""
        return self._canvas.bg_color

    @property
    def commands(self) -> tuple[DrawCommand, ...]:
        """Return the draw commands, each a typed ``DrawCommand`` value."""
        return self._commands

    @property
    def tooltip(self) -> str | None:
        """Return the hover-tooltip text, or ``None`` for no tooltip."""
        return self._tooltip

    @property
    def align(self) -> DrawAlign:
        """Return where the canvas sits in a cell wider than itself."""
        return self._canvas.align

    @property
    def regions(self) -> tuple[DrawRegion, ...]:
        """Return the canvas-local click targets in declaration order."""
        return self._selection.regions

    @property
    def open_regions(self) -> tuple[DrawRegion, ...]:
        """Return the click targets still open to the user."""
        return self._selection.open_regions

    @property
    def marks(self) -> DrawMarks:
        """Return the marks, where they show and the user's pick."""
        return self._selection.marks

    def stamp_show(self, generation: int) -> None:
        """Bind remote interactions to the Hub's current installation."""
        self._selection.stamp_show(generation)

    @property
    def generation(self) -> int:
        """Return the installed showing number, or zero before admission."""
        return self._selection.generation

    def selection_value(self, region_id: str) -> str:
        """Include the showing in the Display's wire value, not in app payloads."""
        return self._selection.wire_value(region_id)

    @property
    def region_revision(self) -> int:
        """Return the target map version replicated to the Display."""
        return self._selection.revision

    def _set_regions(self, value: object) -> None:
        self._selection = self._selection.with_regions(DrawRegion.decode_all(value))

    def _set_marks(self, value: object) -> None:
        """Replace the named mark definitions."""
        self._remark(self.marks.with_definitions(value))

    def _set_marked(self, value: object) -> None:
        """Replace which regions show which mark, which clears ``picked``."""
        self._remark(self.marks.with_marked(value))

    def _set_pick_mark(self, value: object) -> None:
        """Replace the mark a click leaves."""
        self._remark(self.marks.with_pick_mark(value))
        self._bind_pick_handler()

    def _set_picked(self, value: object) -> None:
        """Record a click's choice, or clear it."""
        self._remark(self.marks.with_picked(value))

    def _remark(self, marks: DrawMarks) -> None:
        self._selection = self._selection.with_marks(marks)

    def _bind_pick_handler(self) -> None:
        """Keep the pick recorder first among click handlers while marking."""
        self._handlers = RecordPickOnClick.first_among(
            self, self._handlers, wanted=self.marks.records_picks
        )

    def validate(self) -> tuple[ValidationError, ...]:
        """Reject a hit target the canvas clips or no handler would hear."""
        return self._selection.errors(self._canvas, self.handler_count)

    def build_remote_event(
        self,
        *,
        event_kind: str | None,
        scene_id: SceneId,
        owner_id: ClientId,
        value: object,
    ) -> ValueChanged:
        """Accept only selections of targets in the current scene."""
        return self._selection.event(event_kind, scene_id, owner_id, value)

    def _remote_dispatch_specs(self) -> tuple[RemoteDispatchSpec, ...]:
        return self._selection.specs()

    def _set_width(self, value: object) -> None:
        """Replace the canvas width (used by ``Element.apply_patch``)."""
        self._canvas = self._canvas.with_width(value)

    def _set_height(self, value: object) -> None:
        """Replace the canvas height (used by ``Element.apply_patch``)."""
        self._canvas = self._canvas.with_height(value)

    def _set_bg_color(self, value: object) -> None:
        """Replace the background color (used by ``Element.apply_patch``)."""
        self._canvas = self._canvas.with_bg_color(value)

    def _set_commands(self, value: object) -> None:
        """Replace the commands, rejecting a malformed one (``Element.apply_patch``)."""
        self._commands = DrawCommandDecoder.default().decode_all(value, "commands")

    def _set_tooltip(self, value: object) -> None:
        """Replace the tooltip text (used by ``Element.apply_patch``)."""
        self._tooltip = PatchField("tooltip").as_optional_str(value)

    def _set_align(self, value: object) -> None:
        """Replace the alignment (used by ``Element.apply_patch``)."""
        self._canvas = self._canvas.with_align(value)

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire representation."""
        return JsonDrawEncoder().encode(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> Self:
        """Construct a DrawElement from a JSON-decoded mapping."""
        decoder = JsonDrawDecoder(
            renderer_factory=RAISING_FACTORY,
            emit=NO_EMIT,
            element_cls=cls,
            handler_decoder=build_standalone_value_handler_decoder(
                RaisingPublishSink("DrawElement.from_dict")
            ),
        )
        # ``element_cls=cls`` guarantees the concrete subtype; the decoder's
        # annotation is the supertype, so narrow to ``Self`` for the Protocol.
        return cast("Self", decoder.decode(d))

    def resolved_props(self) -> Mapping[str, object]:
        """Return the full resolved state, including defaulted fields."""
        return {
            "width": self.width,
            "height": self.height,
            "bg_color": self.bg_color,
            "commands": [cmd.to_dict() for cmd in self._commands],
            "regions": [region.to_dict() for region in self.regions],
            "tooltip": self._tooltip,
            "align": self.align,
            **self.marks.every_field(),
        }
