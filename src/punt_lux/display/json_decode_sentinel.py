"""JsonDecodeSentinel -- the Display's fail-loud JSON element decoder."""

from __future__ import annotations

from typing import TYPE_CHECKING, Final, cast, final

from punt_lux.display.replica.emit import NoOpEmit
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.elements.container_dispatch import dispatch
from punt_lux.wire.model.raising_publish_sink import RaisingPublishSink
from punt_lux.wire.model.renderers.raising import RaisingRendererFactory

if TYPE_CHECKING:
    from punt_lux.wire.model.handlers.publish_sink import PublishSink

__all__ = ["JsonDecodeSentinel"]

_OWNER: Final = "RenderLoop._luxd_factory"


@final
class JsonDecodeSentinel:
    """Bind a decoder that fails loud to the shared container-dispatch target.

    Inbound scenes cross as pickles, so the Display never JSON-decodes a tree and
    this is not on the scene path; it is the sentinel for any JSON element decode
    here. The Display may not own business publish, so a container decoded through
    it fails loud (``RaisingRendererFactory`` + ``RaisingPublishSink``) rather than
    running locally.
    """

    __slots__ = ()

    @staticmethod
    def install() -> JsonElementFactory:
        """Build the sentinel factory, install it for containers, and return it."""
        # Structural match: the sink satisfies PublishSink without inheriting it.
        sink = cast("PublishSink", RaisingPublishSink(_OWNER))
        factory = JsonElementFactory(
            renderer_factory=RaisingRendererFactory(),
            emit=NoOpEmit(),
            publish_sink=sink,
        )
        dispatch.install_from_dict(factory.element_from_dict)
        return factory
