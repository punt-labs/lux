"""Standalone ``HandlerDecoder[NodeSelected]`` builder for TreeElement.

Mirrors the standalone tab-bar handler: a tree without a parent composite model
has no verb vocabulary, so the explicit factory registry holds only ``noop``. The
built-in state-sync handler (``_UpdateNodeSelectionHandler``) is installed separately
by ``JsonTreeDecoder`` before any wire handlers. The decorator registry binds to
whatever ``PublishSink`` the caller supplies — that is the business-publish path
a wire ``publish`` handler on ``NodeSelected`` lets an agent
receive the clicked node as an app event.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from punt_lux.wire.model.event_protocol import Handler
from punt_lux.wire.model.handler_decoder import FactoryRegistry, HandlerDecoder
from punt_lux.wire.model.handlers import DecoratorRegistry
from punt_lux.wire.model.node_selection_interaction import NodeSelected

if TYPE_CHECKING:
    from punt_lux.wire.model.handlers.publish_sink import PublishSink

__all__ = ["build_standalone_node_selection_handler_decoder"]


class _NoopNodeSelectionHandler:
    """Serializable no-op handler for ``NodeSelected``."""

    def __call__(self, _event: NodeSelected) -> None:
        return None


def build_standalone_node_selection_handler_decoder(
    sink: PublishSink,
) -> HandlerDecoder[NodeSelected]:
    """Return the ``HandlerDecoder`` for a standalone TreeElement.

    Registers one explicit factory — ``noop`` — used when the only side effect is
    a decorator like ``publish``. The built-in state-sync handler is installed
    directly by ``JsonTreeDecoder`` so every decoded selectable tree keeps its
    selection mirrored even when the wire JSON declares no handlers.
    """
    factories: FactoryRegistry[NodeSelected] = FactoryRegistry()

    def _build_noop(_params: Mapping[str, object]) -> Handler[NodeSelected]:
        return _NoopNodeSelectionHandler()

    factories.register("noop", _build_noop)
    decorators = DecoratorRegistry(sink=sink)
    return HandlerDecoder(factories=factories, decorators=decorators)
