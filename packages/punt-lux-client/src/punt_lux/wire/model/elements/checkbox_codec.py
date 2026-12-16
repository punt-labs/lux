"""JsonCheckboxDecoder + JsonCheckboxEncoder — wire codec for ``CheckboxElement``.

Per the text/text_codec split pattern: the codec body that used to live
on ``CheckboxElement`` (frozen dataclass) moves into this sibling module.
``CheckboxElement.to_dict`` / ``CheckboxElement.from_dict`` remain as
short delegators so the runtime-checkable ``wire.model.element.Element``
Protocol stays satisfied.

The decoder injects the tier's ``renderer_factory`` + ``emit`` at
construction so the element is born with its DI wired in.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, cast

from punt_lux.kernel.tracing import trace
from punt_lux.wire.model.elements._util import strip_none
from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.value_change_handlers import ApplyPatchOnChange
from punt_lux.wire.model.interaction import ValueChanged
from punt_lux.wire.model.patch_value_error import PatchValueError

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.checkbox import CheckboxElement
    from punt_lux.wire.model.handler_decoder import HandlerDecoder
    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["JsonCheckboxDecoder", "JsonCheckboxEncoder"]


_CHECKBOX_EVENT_TYPES: dict[str, type[ValueChanged]] = {"changed": ValueChanged}


class JsonCheckboxDecoder:
    """Decode a wire dict to a fully-constructed ``CheckboxElement``.

    Constructed once per tier with that tier's ``renderer_factory`` +
    ``emit`` + ``HandlerDecoder``; every decoded element is born with
    the same injected DI. Boundary validation (PY-EH-1) routes through
    ``ElementWireContext``.

    Parallel to ``JsonButtonDecoder``: always registers the built-in
    ``ApplyPatchOnChange`` for state sync, then installs any
    wire-declared handlers from the ``handlers`` key.
    """

    _rf: RendererFactory
    _emit: Emit
    _cls: type[CheckboxElement]
    _handler_decoder: HandlerDecoder[ValueChanged]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory,
        emit: Emit,
        element_cls: type[CheckboxElement],
        handler_decoder: HandlerDecoder[ValueChanged],
    ) -> Self:
        self = super().__new__(cls)
        self._rf = renderer_factory
        self._emit = emit
        self._cls = element_cls
        self._handler_decoder = handler_decoder
        return self

    @trace
    def decode(self, raw: Mapping[str, object]) -> CheckboxElement:
        """Construct a CheckboxElement from a JSON-decoded mapping."""
        ctx = ElementWireContext.for_kind("checkbox")
        elem = self._cls(
            renderer_factory=self._rf,
            emit=self._emit,
            id=ctx.require_id(raw),
            label=ctx.optional_str(raw, "label", default=""),
            value=ctx.optional_bool(raw, "value", default=False),
            tooltip=ctx.optional_nullable_str(raw, "tooltip"),
        )
        elem.add_handler(ValueChanged, ApplyPatchOnChange(elem, field="value"))
        self._install_handlers(elem, raw)
        return elem

    def _install_handlers(
        self, elem: CheckboxElement, raw: Mapping[str, object]
    ) -> None:
        """Install value-changed handlers declared by the wire ``handlers`` list."""
        handlers_raw = raw.get("handlers")
        if handlers_raw is None:
            return
        if not isinstance(handlers_raw, list):
            msg = (
                f"checkbox 'handlers' must be a list, got {type(handlers_raw).__name__}"
            )
            raise PatchValueError(msg)
        for i, spec in enumerate(cast("list[object]", handlers_raw)):
            if not isinstance(spec, dict):
                msg = (
                    f"checkbox 'handlers[{i}]' must be a mapping, "
                    f"got {type(spec).__name__}"
                )
                raise PatchValueError(msg)
            spec_map = cast("Mapping[str, object]", spec)
            event_type = self._resolve_event_type(spec_map, i)
            handler = self._handler_decoder.decode_spec(spec_map)
            elem.add_handler(event_type, handler)

    @staticmethod
    def _resolve_event_type(
        spec: Mapping[str, object], index: int
    ) -> type[ValueChanged]:
        """Map the wire ``event`` string to its typed event class."""
        event_name = spec.get("event")
        if not isinstance(event_name, str) or not event_name:
            msg = (
                f"checkbox 'handlers[{index}]' requires an 'event' string, "
                f"got {event_name!r}"
            )
            raise PatchValueError(msg)
        event_type = _CHECKBOX_EVENT_TYPES.get(event_name)
        if event_type is None:
            known = sorted(_CHECKBOX_EVENT_TYPES)
            msg = (
                f"checkbox 'handlers[{index}].event' = {event_name!r} is not "
                f"recognised (expected one of {known})"
            )
            raise PatchValueError(msg)
        return event_type


class JsonCheckboxEncoder:
    """Encode a ``CheckboxElement`` to its JSON-compatible wire dict.

    Stateless. ``tooltip`` is omitted when absent; every other field is
    always emitted.
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: CheckboxElement) -> dict[str, object]:
        """Serialize a CheckboxElement to a JSON-compatible dict."""
        return strip_none(
            {
                "kind": elem.kind,
                "id": elem.id,
                "label": elem.label,
                "value": elem.value,
                "tooltip": elem.tooltip,
            }
        )
