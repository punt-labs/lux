"""Standalone ``HandlerDecoder[LinkClicked]`` builder for MarkdownElement.

A markdown block has no parent model, so the factory registry holds only
``noop``: the click exists to fire a decorator such as ``publish``, which binds
to whatever ``PublishSink`` the caller supplies.
"""

from __future__ import annotations

from collections.abc import Mapping
from typing import TYPE_CHECKING

from punt_lux.wire.model.event_protocol import Handler
from punt_lux.wire.model.handler_decoder import FactoryRegistry, HandlerDecoder
from punt_lux.wire.model.handlers import DecoratorRegistry
from punt_lux.wire.model.link_interaction import LinkClicked

if TYPE_CHECKING:
    from punt_lux.wire.model.handlers.publish_sink import PublishSink

__all__ = ["build_standalone_link_handler_decoder"]


class _NoopLinkHandler:
    """Serializable no-op handler for ``LinkClicked``."""

    def __call__(self, _event: LinkClicked) -> None:
        return None


def build_standalone_link_handler_decoder(
    sink: PublishSink,
) -> HandlerDecoder[LinkClicked]:
    """Return the noop-only ``HandlerDecoder`` for a MarkdownElement."""
    factories: FactoryRegistry[LinkClicked] = FactoryRegistry()

    def _build_noop(_params: Mapping[str, object]) -> Handler[LinkClicked]:
        return _NoopLinkHandler()

    factories.register("noop", _build_noop)
    return HandlerDecoder(factories=factories, decorators=DecoratorRegistry(sink=sink))
