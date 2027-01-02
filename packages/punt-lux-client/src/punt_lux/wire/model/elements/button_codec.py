"""JsonButtonDecoder + JsonButtonEncoder — wire codec for ``ButtonElement``.

The codec sits beside its element class, mirroring the ``text`` /
``text_codec`` split. ``ButtonElement.to_dict`` / ``from_dict`` remain on
the class as short delegators so the runtime-checkable
``wire.model.element.Element`` Protocol stays satisfied.

The decoder receives the tier's ``renderer_factory`` and ``emit`` plus a
``handler_decoder`` from the wire dispatcher. The ``handler_decoder`` is
REQUIRED — a decoder without one cannot install ``handlers`` entries from
the wire spec, and the directive bans silent drops of declarative
handlers. Construction raises ``TypeError`` if it is missing. Also raises
at decode time when a ``handlers[i].event`` does not match the supported
event vocabulary for ButtonElement (only ``"click"`` today) — a typo or
unsupported event must surface loud, not silently install on the wrong
dispatch slot.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.elements._util import strip_none
from punt_lux.wire.model.elements.button_publish import ButtonPublish, PublishOnClick
from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.wire_handler_list import WireHandlerList
from punt_lux.wire.model.interaction import ButtonClicked

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.button import ButtonElement
    from punt_lux.wire.model.handler_decoder import HandlerDecoder
    from punt_lux.wire.model.handlers.publish_sink import PublishSink
    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["JsonButtonDecoder", "JsonButtonEncoder"]


# The single wire-event vocabulary the ButtonElement understands. The
# decoder validates each handler spec's ``event`` against this table at
# decode time; an unrecognised event raises ``ValueError`` rather than
# silently installing on the click dispatch slot.
_BUTTON_EVENT_TYPES: dict[str, type[ButtonClicked]] = {"click": ButtonClicked}


class JsonButtonDecoder:
    """Decode a wire dict to a fully-constructed ``ButtonElement``.

    Constructed once per tier with that tier's ``renderer_factory``,
    ``emit``, and a ``HandlerDecoder[ButtonClicked]`` wired to the
    Button handler catalog. The handler decoder is REQUIRED —
    construction raises ``TypeError`` if it is missing, so a wire spec
    carrying ``handlers`` can never silently drop them on the floor.
    Specs without ``handlers`` decode normally; the Element ABC is born
    with an empty registry which subsequent ``add_handler`` calls
    populate.
    """

    _rf: RendererFactory
    _emit: Emit
    _cls: type[ButtonElement]
    _handlers: WireHandlerList[ButtonClicked]
    _publish_sink: PublishSink

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory,
        emit: Emit,
        element_cls: type[ButtonElement],
        handler_decoder: HandlerDecoder[ButtonClicked],
        publish_sink: PublishSink,
    ) -> Self:
        self = super().__new__(cls)
        self._rf = renderer_factory
        self._emit = emit
        self._cls = element_cls
        self._handlers = WireHandlerList(
            kind="button", event_types=_BUTTON_EVENT_TYPES, decoder=handler_decoder
        )
        self._publish_sink = publish_sink
        return self

    def decode(self, raw: Mapping[str, object]) -> ButtonElement:
        """Construct a ButtonElement from a JSON-decoded mapping."""
        ctx = ElementWireContext.for_kind("button")
        publish = self._publish_from_wire(raw)
        elem = self._cls(
            renderer_factory=self._rf,
            emit=self._emit,
            id=ctx.require_id(raw),
            label=ctx.optional_str(raw, "label", default=""),
            action=ctx.optional_nullable_str(raw, "action"),
            disabled=ctx.optional_bool(raw, "disabled", default=False),
            small=ctx.optional_bool(raw, "small", default=False),
            arrow=ctx.optional_nullable_str(raw, "arrow"),
            tooltip=ctx.optional_nullable_str(raw, "tooltip"),
            publish=publish,
            width=ctx.optional_int(raw, "width"),
            height=ctx.optional_int(raw, "height"),
        )
        self._handlers.install(elem, raw)
        self._install_publish(elem, publish)
        return elem

    @staticmethod
    def _publish_from_wire(raw: Mapping[str, object]) -> ButtonPublish | None:
        """Build the publish declaration from the wire ``publish`` field, if present."""
        entry = raw.get("publish")
        return None if entry is None else ButtonPublish.from_wire(entry)

    def _install_publish(
        self, elem: ButtonElement, publish: ButtonPublish | None
    ) -> None:
        """Install the click handler that fires a declared publish through the sink.

        Added to the same click bucket as the button's other handlers, so the
        Display collapses them together for remote dispatch and the Hub fires them
        together on the authoritative copy. The handler reads the button's current
        declaration at click time. A button that declares no publish installs none.
        """
        if publish is not None:
            elem.add_handler(ButtonClicked, PublishOnClick(self._publish_sink, elem))


class JsonButtonEncoder:
    """Encode a ``ButtonElement`` to its JSON-compatible wire dict.

    Stateless. Default-valued fields are omitted; the rest are always
    emitted.
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: ButtonElement) -> dict[str, object]:
        """Serialize a ButtonElement to a JSON-compatible dict."""
        declaration = elem.publish
        payload: dict[str, object | None] = {
            "kind": elem.kind,
            "id": elem.id,
            "label": elem.label,
            "width": elem.width,
            "height": elem.height,
            "action": elem.action,
            "tooltip": elem.tooltip,
            "publish": None if declaration is None else declaration.to_wire(),
        }
        if elem.disabled:
            payload["disabled"] = True
        if elem.small:
            payload["small"] = True
        if elem.arrow is not None:
            payload["arrow"] = elem.arrow
        return strip_none(payload)
