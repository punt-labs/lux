"""Standalone ``HandlerDecoder[NodeEvent]`` builder for TreeElement.

Mirrors the standalone tab-bar handler: a tree without a parent composite model
has no verb vocabulary, so the explicit factory registry holds only ``noop``. The
built-in state-sync handlers are installed separately by ``JsonTreeDecoder``
before any wire handlers. The decorator registry binds to whatever
``PublishSink`` the caller supplies, which is the business-publish path: a wire
``publish`` handler on ``node_selected`` or ``node_toggled`` lets an agent receive
the clicked or toggled node as an app event.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from punt_lux.wire.model.event_protocol import Handler
from punt_lux.wire.model.handler_decoder import FactoryRegistry, HandlerDecoder
from punt_lux.wire.model.handlers import DecoratorRegistry
from punt_lux.wire.model.node_event import NodeEvent

if TYPE_CHECKING:
    from punt_lux.wire.model.handlers.publish_sink import PublishSink

__all__ = ["build_standalone_node_selection_handler_decoder"]


class _NoopNodeSelectionHandler:
    """Serializable no-op handler for a node event."""

    def __call__(self, _event: NodeEvent) -> None:
        return None


def build_standalone_node_selection_handler_decoder(
    sink: PublishSink,
) -> HandlerDecoder[NodeEvent]:
    """Return the ``HandlerDecoder`` for a standalone TreeElement.

    Registers one explicit factory — ``noop`` — used when the only side effect is
    a decorator like ``publish``. The built-in state-sync handlers are installed
    directly by ``JsonTreeDecoder`` so every decoded tree keeps its open state, and
    every selectable one its selection, mirrored even when the wire JSON declares
    no handlers.
    """
    factories: FactoryRegistry[NodeEvent] = FactoryRegistry()

    def _build_noop(_params: Mapping[str, object]) -> Handler[NodeEvent]:
        return _NoopNodeSelectionHandler()

    factories.register("noop", _build_noop)
    decorators = DecoratorRegistry(sink=sink)
    return HandlerDecoder(factories=factories, decorators=decorators)
