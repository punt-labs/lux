"""JsonSelectableDecoder + JsonSelectableEncoder — wire codec for ``SelectableElement``.

Per the checkbox/checkbox_codec split: the codec body that would otherwise live
on ``SelectableElement`` moves into this sibling module. ``SelectableElement``'s
``to_dict`` / ``from_dict`` remain short delegators so the runtime-checkable
``wire.model.element.Element`` Protocol stays satisfied.

The decoder injects the tier's ``renderer_factory`` + ``emit`` at construction so
the element is born with its DI wired in, then always installs the built-in
``ApplyPatchOnChange`` state-sync handler on the ``selected`` field — the
checkbox pattern with the ``selected`` wire key.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.kernel.tracing import trace
from punt_lux.wire.model.elements._util import strip_none
from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.value_change_handlers import ApplyPatchOnChange
from punt_lux.wire.model.elements.wire_handler_list import WireHandlerList
from punt_lux.wire.model.interaction import ValueChanged

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.selectable import SelectableElement
    from punt_lux.wire.model.handler_decoder import HandlerDecoder
    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["JsonSelectableDecoder", "JsonSelectableEncoder"]


_SELECTABLE_EVENT_TYPES: dict[str, type[ValueChanged]] = {"changed": ValueChanged}


class JsonSelectableDecoder:
    """Decode a wire dict to a fully-constructed ``SelectableElement``.

    Constructed once per tier with that tier's ``renderer_factory`` + ``emit`` +
    ``HandlerDecoder``; every decoded element is born with the same injected DI.
    Boundary validation (PY-EH-1) routes through ``ElementWireContext``.

    Parallel to ``JsonCheckboxDecoder``: always registers the built-in
    ``ApplyPatchOnChange`` for state sync, then installs any wire-declared
    handlers from the ``handlers`` key.
    """

    _rf: RendererFactory
    _emit: Emit
    _cls: type[SelectableElement]
    _handlers: WireHandlerList[ValueChanged]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory,
        emit: Emit,
        element_cls: type[SelectableElement],
        handler_decoder: HandlerDecoder[ValueChanged],
    ) -> Self:
        self = super().__new__(cls)
        self._rf = renderer_factory
        self._emit = emit
        self._cls = element_cls
        self._handlers = WireHandlerList(
            kind="selectable",
            event_types=_SELECTABLE_EVENT_TYPES,
            decoder=handler_decoder,
        )
        return self

    @trace
    def decode(self, raw: Mapping[str, object]) -> SelectableElement:
        """Construct a SelectableElement from a JSON-decoded mapping."""
        ctx = ElementWireContext.for_kind("selectable")
        elem = self._cls(
            renderer_factory=self._rf,
            emit=self._emit,
            id=ctx.require_id(raw),
            label=ctx.optional_str(raw, "label", default=""),
            selected=ctx.optional_bool(raw, "selected", default=False),
            tooltip=ctx.optional_nullable_str(raw, "tooltip"),
        )
        elem.add_handler(ValueChanged, ApplyPatchOnChange(elem, field="selected"))
        self._handlers.install(elem, raw)
        return elem


class JsonSelectableEncoder:
    """Encode a ``SelectableElement`` to its JSON-compatible wire dict.

    Stateless. ``selected`` is emitted unconditionally (a False row states
    ``selected: false``) — the design states the value, it does not omit it.
    ``tooltip`` is dropped by ``strip_none`` when absent; a present tooltip now
    round-trips (the legacy ``to_dict`` silently dropped it).
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: SelectableElement) -> dict[str, object]:
        """Serialize a SelectableElement to a JSON-compatible dict."""
        return strip_none(
            {
                "kind": elem.kind,
                "id": elem.id,
                "label": elem.label,
                "selected": elem.selected,
                "tooltip": elem.tooltip,
            }
        )
