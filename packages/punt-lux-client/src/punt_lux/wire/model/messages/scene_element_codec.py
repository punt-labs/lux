"""Transport a scene's elements as per-kind JSON across the Hub→Display wire.

Every element crosses as the same JSON wire dict an agent sends, written by the
per-kind encoders and read back by the per-kind decoders of the closed kind list
(``DEFAULT_ABC_REGISTRY``). Nothing on the read path can construct a class the
wire names or run code a peer sent: a ``kind`` outside the list, a field of the
wrong type, an image that names a file path, and a malformed handler table are
each refused by name, and the frame reader has already capped the frame's size
and nesting depth before this codec sees it (DES-111).

The Hub's handlers are code and never cross. The scene's ``remote_handlers``
table carries how many each interactive bucket holds, and the decode installs
stand-ins for them so the Display wraps those buckets for remote dispatch.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Any, Self, cast, final

from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.element_factory import JsonElementFactory
from punt_lux.wire.model.elements.image import ImageElement
from punt_lux.wire.model.encoder_factory import JsonEncoderFactory
from punt_lux.wire.model.messages.remote_handler_table import RemoteHandlerTable
from punt_lux.wire.model.messages.scene_image_inliner import SceneImageInliner
from punt_lux.wire.model.raising_publish_sink import RaisingPublishSink
from punt_lux.wire.model.renderers.raising import RaisingRendererFactory
from punt_lux.wire.model.validation_walk import HasChildElements

if TYPE_CHECKING:
    from collections.abc import Sequence

    from punt_lux.wire.model.elements import Element as WireElement

__all__ = ["SceneElementCodec"]


def _drop_emit(_msg: object) -> None:
    """Drop a decode-time emit: a scene's elements reach the Hub only by events."""


@final
class SceneElementCodec:
    """Encode/decode a scene's elements and their remote-handler table."""

    __slots__ = ("_decoder", "_encoder")

    _encoder: JsonEncoderFactory
    _decoder: JsonElementFactory | None

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._encoder = JsonEncoderFactory()
        self._decoder = None
        return self

    def encode_all(self, elements: Sequence[Element]) -> list[dict[str, object]]:
        """Encode each root to its JSON wire dict, with image files sent as data."""
        encoded = [self._encoder.encode(element) for element in elements]
        SceneImageInliner().embed(encoded)
        return encoded

    @staticmethod
    def encode_handlers(elements: Sequence[Element]) -> dict[str, dict[str, int]]:
        """Return the scene's ``remote_handlers`` table from the Hub's elements."""
        return RemoteHandlerTable.of(elements).wire()

    def decode_all(self, raw: object, raw_handlers: object) -> list[WireElement]:
        """Decode the wire elements and stand in for the Hub's declared handlers.

        Omission or a non-list is malformed, not empty. Each entry decodes
        through this codec's own factory, whose decoders accept only the closed
        kind list; a path image is refused; then the handler table is checked
        against the decoded tree and installed.
        """
        if not isinstance(raw, list):
            msg = f"scene elements must be a present list, got {type(raw).__name__}"
            raise ValueError(msg)
        # Refused before any agent-facing decoder builds a handler chain: a Hub
        # never sends ``handlers``, and the table above is the only source.
        self._refuse_declared_handlers(cast("list[object]", raw))
        factory = self._scene_decoder()
        elements = [
            self._require_element(factory.element_from_dict(entry))
            for entry in cast("list[object]", raw)
        ]
        self._refuse_path_images(elements)
        RemoteHandlerTable.from_wire(raw_handlers).install(elements)
        # Every decoder of the closed kind list builds a member of the wire union.
        return cast("list[WireElement]", elements)

    def _scene_decoder(self) -> JsonElementFactory:
        """Return the decoder, built on first use.

        It is this codec's own, not a tier's: a scene's elements render only
        after the Display rebinds them, and a Display never publishes, so the
        renderer and the publish sink both fail loud. Building it here leaves
        the tier's container dispatch as the tier installed it.
        """
        if self._decoder is None:
            self._decoder = JsonElementFactory(
                renderer_factory=RaisingRendererFactory(),
                emit=_drop_emit,
                publish_sink=RaisingPublishSink("SceneElementCodec.decode_all"),
            )
        return self._decoder

    @staticmethod
    def _require_element(decoded: Any) -> Element:
        """Return ``decoded`` as an Element; the factory returns nothing else."""
        if not isinstance(decoded, Element):
            msg = f"scene element decoded to {type(decoded).__name__}, not an Element"
            raise TypeError(msg)
        return decoded

    @classmethod
    def _refuse_declared_handlers(cls, entries: Sequence[object]) -> None:
        """Refuse an element wire dict that declares its own ``handlers``."""
        for entry in entries:
            if not isinstance(entry, dict):
                continue
            node = cast("dict[str, object]", entry)
            if "handlers" in node:
                msg = (
                    f"scene element {node.get('id')!r} declares handlers; a scene "
                    "carries only the remote_handlers table"
                )
                raise ValueError(msg)
            children = node.get("children")
            if isinstance(children, list):
                cls._refuse_declared_handlers(cast("list[object]", children))
            tabs = node.get("tabs")
            if isinstance(tabs, list):
                for tab in cast("list[object]", tabs):
                    if isinstance(tab, dict):
                        tab_children = cast("dict[str, object]", tab).get("children")
                        if isinstance(tab_children, list):
                            cls._refuse_declared_handlers(
                                cast("list[object]", tab_children)
                            )

    @classmethod
    def _refuse_path_images(cls, elements: Sequence[object]) -> None:
        """Refuse an image that names a file: the Display must not open it."""
        for element in elements:
            if isinstance(element, ImageElement) and element.path is not None:
                msg = (
                    f"scene image {element.id!r} names a file path; a Hub sends "
                    "image data, never a path the Display would open"
                )
                raise ValueError(msg)
            if isinstance(element, HasChildElements):
                cls._refuse_path_images(element.child_elements())
