"""JsonDrawDecoder + JsonDrawEncoder — wire codec for ``DrawElement``.

The codec body lives in this sibling module rather than on ``DrawElement``.
``DrawElement.to_dict`` / ``DrawElement.from_dict`` remain short delegators so
the runtime-checkable ``wire.model.element.Element`` Protocol stays satisfied.

The decoder injects the tier's ``renderer_factory`` + ``emit`` at construction;
off the display tier that is the fail-loud sentinel, which the Display rebinds
post-receive. Commands decode through ``DrawCommandDecoder.decode_all``, so a
malformed command raises ``ValueError`` at the boundary — the invalid canvas
never reaches the display.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.elements._util import strip_none
from punt_lux.wire.model.elements.draw_canvas import DRAW_ALIGNS
from punt_lux.wire.model.elements.draw_decoder import DrawCommandDecoder
from punt_lux.wire.model.elements.draw_marks import DrawMarks
from punt_lux.wire.model.elements.draw_region import DrawRegion
from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.wire_handler_list import WireHandlerList
from punt_lux.wire.model.interaction import ValueChanged

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.draw import DrawElement
    from punt_lux.wire.model.handler_decoder import HandlerDecoder
    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["JsonDrawDecoder", "JsonDrawEncoder"]


class JsonDrawDecoder:
    """Decode a wire dict to a fully-constructed ``DrawElement``.

    Constructed once per tier with that tier's ``renderer_factory`` + ``emit``;
    every decoded element is born with the same injected DI. Boundary validation
    (PY-EH-1) routes through ``ElementWireContext`` and
    ``DrawCommandDecoder.decode_all`` so a non-int size or a malformed command
    raises a typed ``ValueError``.
    """

    _rf: RendererFactory
    _emit: Emit
    _cls: type[DrawElement]
    _handlers: WireHandlerList[ValueChanged]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory,
        emit: Emit,
        element_cls: type[DrawElement],
        handler_decoder: HandlerDecoder[ValueChanged],
    ) -> Self:
        self = super().__new__(cls)
        self._rf = renderer_factory
        self._emit = emit
        self._cls = element_cls
        self._handlers = WireHandlerList(
            kind="draw", event_types={"click": ValueChanged}, decoder=handler_decoder
        )
        return self

    def decode(self, raw: Mapping[str, object]) -> DrawElement:
        """Construct a DrawElement from a JSON-decoded mapping."""
        ctx = ElementWireContext.for_kind("draw")
        elem = self._cls(
            regions=DrawRegion.decode_all(raw.get("regions", ())),
            region_revision=ctx.optional_int_with_default(
                raw, "region_revision", default=0
            ),
            renderer_factory=self._rf,
            emit=self._emit,
            id=ctx.require_id(raw),
            width=ctx.optional_int_with_default(raw, "width", default=400),
            height=ctx.optional_int_with_default(raw, "height", default=300),
            bg_color=ctx.optional_nullable_str(raw, "bg_color"),
            commands=DrawCommandDecoder.default().decode_all(
                raw.get("commands", ()), "commands"
            ),
            tooltip=ctx.optional_nullable_str(raw, "tooltip"),
            marks=DrawMarks.decode(raw),
            align=ctx.optional_choice(
                raw, "align", choices=DRAW_ALIGNS, default="left"
            ),
        )
        elem.stamp_show(ctx.optional_int_with_default(raw, "generation", default=0))
        self._handlers.install(elem, raw)
        return elem


class JsonDrawEncoder:
    """Encode a ``DrawElement`` to its JSON-compatible wire dict.

    Stateless. ``bg_color`` and ``tooltip`` are omitted when absent, and
    ``align`` when it is ``left``; the other size and command fields are always
    emitted.
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: DrawElement) -> dict[str, object]:
        """Serialize a DrawElement to a JSON-compatible dict."""
        return strip_none(
            {
                "kind": elem.kind,
                "id": elem.id,
                "generation": elem.generation or None,
                "region_revision": elem.region_revision or None,
                "width": elem.width,
                "height": elem.height,
                "bg_color": elem.bg_color,
                "commands": [cmd.to_dict() for cmd in elem.commands],
                "regions": [region.to_dict() for region in elem.regions] or None,
                "tooltip": elem.tooltip,
                "align": None if elem.align == "left" else elem.align,
                **elem.marks.to_dict(),
            }
        )
