"""MarkdownElement — a block of rendered markdown text on the Element ABC.

ABC subclass with keyword-only ``__new__``. Sentinel defaults on
``renderer_factory`` and ``emit`` (shared through ``abc_di_defaults``) keep
direct construction compiling; the Display binds the real factory in its
post-receive rebind. Markdown is a leaf — no children — whose only
interactions are a clicked link, wikilink or heading (``MarkdownEvent``). Its
optional capabilities — dialect, document mode, folding, file and image sources,
fenced tables, selection — live in one ``MarkdownFeatures`` value. A combination
that cannot be shown is refused when the features are built.

The codec body lives in ``markdown_codec.py`` (``JsonMarkdownEncoder`` /
``JsonMarkdownDecoder``); ``to_dict`` and ``from_dict`` remain on the class
as short delegators so the runtime-checkable ``wire.model.element.Element``
Protocol stays satisfied.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Literal, Self, cast

from punt_lux.wire.model.element_abc import Element
from punt_lux.wire.model.elements.abc_di_defaults import NO_EMIT, RAISING_FACTORY
from punt_lux.wire.model.elements.markdown_click_host import MarkdownClickHost
from punt_lux.wire.model.elements.markdown_codec import (
    JsonMarkdownDecoder,
    JsonMarkdownEncoder,
)
from punt_lux.wire.model.elements.markdown_content import MarkdownContent
from punt_lux.wire.model.elements.markdown_features import (
    PLAIN_FEATURES,
    MarkdownFeatures,
)
from punt_lux.wire.model.raising_publish_sink import RaisingPublishSink
from punt_lux.wire.model.standalone_markdown_handler import (
    build_standalone_markdown_handler_decoder,
)

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.renderer import Emit, RendererFactory

__all__ = ["MarkdownElement"]


class MarkdownElement(MarkdownClickHost, Element):
    """Render a block of Markdown text.

    PY-TS-14 OK: ``tooltip`` stays ``str | None`` — absence is the documented
    contract for no tooltip. ``content`` is a total ``str``.
    """

    _id: str
    _shown: MarkdownContent
    _kind: Literal["markdown"]

    def __new__(
        cls,
        *,
        renderer_factory: RendererFactory = RAISING_FACTORY,
        emit: Emit = NO_EMIT,
        id: str,
        content: str,
        tooltip: str | None = None,
        features: MarkdownFeatures = PLAIN_FEATURES,
    ) -> Self:
        self = super().__new__(cls, renderer_factory=renderer_factory, emit=emit)
        self._id = id
        self._shown = MarkdownContent(content, tooltip, features)
        self._kind = "markdown"
        return self

    @property
    def id(self) -> str:
        """Return the element's stable identity within its enclosing Scene."""
        return self._id

    @property
    def kind(self) -> Literal["markdown"]:
        """Return the wire discriminator — always ``"markdown"``."""
        return self._kind

    @property
    def content(self) -> str:
        """Return the markdown source the renderer paints."""
        return self._shown.content

    @property
    def tooltip(self) -> str | None:
        """Return the hover-tooltip text, or ``None`` for no tooltip."""
        return self._shown.tooltip

    @property
    def features(self) -> MarkdownFeatures:
        """Return the optional capabilities this block turns on."""
        return self._shown.features

    def _set_dialect(self, value: object) -> None:
        """Replace the ``dialect`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_dialect(value)

    def _set_document(self, value: object) -> None:
        """Replace the ``document`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_document(value)

    def _set_fold(self, value: object) -> None:
        """Replace the ``fold`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_fold(value)

    def _set_sources(self, value: object) -> None:
        """Replace the ``sources`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_sources(value)

    def _set_fenced(self, value: object) -> None:
        """Replace the ``fenced`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_fenced(value)

    def _set_selectable(self, value: object) -> None:
        """Replace the ``selectable`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_selectable(value)

    def _set_fill(self, value: object) -> None:
        """Replace the ``fill`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_fill(value)

    def _set_start_line(self, value: object) -> None:
        """Replace the ``start_line`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_start_line(value)

    def _set_sizes(self, value: object) -> None:
        """Replace the ``sizes`` feature (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_sizes(value)

    def _set_content(self, value: object) -> None:
        """Replace the markdown source (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_content(value)

    def _set_tooltip(self, value: object) -> None:
        """Replace the tooltip text (used by ``Element.apply_patch``)."""
        self._shown = self._shown.with_tooltip(value)

    def _final_state_errors(self) -> tuple[str, ...]:
        """Refuse a patch that leaves features which cannot be shown together."""
        return (*super()._final_state_errors(), *self._shown.features.errors())

    def to_dict(self) -> dict[str, object]:
        """Return the JSON-compatible wire representation."""
        return JsonMarkdownEncoder().encode(self)

    @classmethod
    def from_dict(cls, d: Mapping[str, object]) -> Self:
        """Construct a MarkdownElement from a JSON-decoded mapping."""
        decoder = JsonMarkdownDecoder(
            renderer_factory=RAISING_FACTORY,
            emit=NO_EMIT,
            element_cls=cls,
            handler_decoder=build_standalone_markdown_handler_decoder(
                RaisingPublishSink("MarkdownElement.from_dict")
            ),
        )
        # ``element_cls=cls`` guarantees the concrete subtype; the decoder's
        # annotation is the supertype, so narrow to ``Self`` for the Protocol.
        return cast("Self", decoder.decode(d))

    def resolved_props(self) -> Mapping[str, object]:
        """Return the full resolved state, including defaulted fields."""
        return self._shown.resolved()
