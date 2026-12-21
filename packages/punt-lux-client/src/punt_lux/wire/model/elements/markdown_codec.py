"""JsonMarkdownDecoder + JsonMarkdownEncoder — wire codec for ``MarkdownElement``.

The codec body lives in this sibling module rather than on
``MarkdownElement``. ``MarkdownElement.to_dict`` / ``MarkdownElement.from_dict``
remain as short delegators so the runtime-checkable
``wire.model.element.Element`` Protocol stays satisfied.

The decoder injects the tier's ``renderer_factory`` + ``emit`` at
construction — off the display tier that is the fail-loud sentinel, which
the Display rebinds post-receive. This encoder/decoder owns ``tooltip``
directly as its own wire field.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.wire.model.elements._util import strip_none
from punt_lux.wire.model.elements.element_wire import ElementWireContext
from punt_lux.wire.model.elements.markdown_features import MarkdownFeatures
from punt_lux.wire.model.elements.wire_handler_list import WireHandlerList
from punt_lux.wire.model.heading_interaction import HeadingClicked
from punt_lux.wire.model.link_interaction import LinkClicked
from punt_lux.wire.model.markdown_events import MarkdownEvent
from punt_lux.wire.model.wikilink_interaction import WikilinkClicked

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.elements.markdown import MarkdownElement
    from punt_lux.wire.model.handler_decoder import HandlerDecoder
    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["JsonMarkdownDecoder", "JsonMarkdownEncoder"]

# The wire-event names a MarkdownElement understands; an unknown name raises
# rather than installing on a bucket.
_MARKDOWN_EVENT_TYPES: dict[str, type[MarkdownEvent]] = {
    LinkClicked.kind: LinkClicked,
    WikilinkClicked.kind: WikilinkClicked,
    HeadingClicked.kind: HeadingClicked,
}


class JsonMarkdownDecoder:
    """Decode a wire dict to a fully-constructed ``MarkdownElement``.

    Constructed once per tier with that tier's ``renderer_factory`` +
    ``emit``; every decoded element is born with the same injected DI.
    Boundary validation (PY-EH-1) routes through ``ElementWireContext`` so a
    non-string ``content`` or ``id`` raises a typed ``ValueError`` with the
    offending field named in the message.
    """

    _rf: RendererFactory
    _emit: Emit
    _cls: type[MarkdownElement]
    _handlers: WireHandlerList[MarkdownEvent]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory,
        emit: Emit,
        element_cls: type[MarkdownElement],
        handler_decoder: HandlerDecoder[MarkdownEvent],
    ) -> Self:
        self = super().__new__(cls)
        self._rf = renderer_factory
        self._emit = emit
        self._cls = element_cls
        self._handlers = WireHandlerList(
            kind="markdown", event_types=_MARKDOWN_EVENT_TYPES, decoder=handler_decoder
        )
        return self

    def decode(self, raw: Mapping[str, object]) -> MarkdownElement:
        """Construct a MarkdownElement from a JSON-decoded mapping."""
        ctx = ElementWireContext.for_kind("markdown")
        elem = self._cls(
            renderer_factory=self._rf,
            emit=self._emit,
            id=ctx.require_id(raw),
            content=ctx.require_str(raw, "content"),
            tooltip=ctx.optional_nullable_str(raw, "tooltip"),
            features=MarkdownFeatures.from_wire(raw),
        )
        self._handlers.install(elem, raw)
        return elem


class JsonMarkdownEncoder:
    """Encode a ``MarkdownElement`` to its JSON-compatible wire dict.

    Stateless. ``tooltip`` is omitted when absent and each feature group when it
    still has its defaults; ``content`` is always emitted.
    """

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def encode(self, elem: MarkdownElement) -> dict[str, object]:
        """Serialize a MarkdownElement to a JSON-compatible dict."""
        return strip_none(
            {
                "kind": elem.kind,
                "id": elem.id,
                "content": elem.content,
                "tooltip": elem.tooltip,
                **elem.features.to_dict(),
            }
        )
