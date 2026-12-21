"""Standalone ``HandlerDecoder[MarkdownEvent]`` builder for MarkdownElement.

A markdown block has no parent model, so the factory registry holds only
``noop``: a click exists to fire a decorator such as ``publish``, which binds
to whatever ``PublishSink`` the caller supplies.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from punt_lux.wire.model.event_protocol import Handler
from punt_lux.wire.model.handler_decoder import FactoryRegistry, HandlerDecoder
from punt_lux.wire.model.handlers import DecoratorRegistry
from punt_lux.wire.model.markdown_events import MarkdownEvent

if TYPE_CHECKING:
    from punt_lux.wire.model.handlers.publish_sink import PublishSink

__all__ = ["build_standalone_markdown_handler_decoder"]


class _NoopMarkdownHandler:
    """Serializable no-op handler for a markdown click."""

    def __call__(self, _event: MarkdownEvent) -> None:
        return None


def build_standalone_markdown_handler_decoder(
    sink: PublishSink,
) -> HandlerDecoder[MarkdownEvent]:
    """Return the noop-only ``HandlerDecoder`` for a MarkdownElement."""
    factories: FactoryRegistry[MarkdownEvent] = FactoryRegistry()

    def _build_noop(_params: Mapping[str, object]) -> Handler[MarkdownEvent]:
        return _NoopMarkdownHandler()

    factories.register("noop", _build_noop)
    return HandlerDecoder(factories=factories, decorators=DecoratorRegistry(sink=sink))
