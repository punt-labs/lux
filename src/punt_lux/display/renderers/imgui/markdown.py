# pyright: reportMissingModuleSource=false
"""ImGuiMarkdownRenderer — Renderer-Protocol adapter for ``MarkdownElement``.

Paints through a per-paint ``MarkdownRenderer`` (which owns the ``imgui_md``
graceful-degradation fallback). ``LeafRenderer`` adds the shared tooltip pass and
records the leaf's rect; its ``measuring`` group spans every line the block
paints, so the recorded rect covers the whole block, not just its last line.
"""

from __future__ import annotations

from collections.abc import Callable
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.renderers.imgui.leaf import LeafRenderer
from punt_lux.display.renderers.markdown_renderer import MarkdownRenderer
from punt_lux.wire.model.elements.markdown import MarkdownElement

if TYPE_CHECKING:
    from punt_lux.display.markdown_links import MarkdownLinks
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory

__all__ = ["ImGuiMarkdownRenderer"]


@final
class ImGuiMarkdownRenderer(LeafRenderer[MarkdownElement]):
    """Paint a MarkdownElement via MarkdownRenderer + the shared tooltip pass."""

    __slots__ = ("_links",)

    _links: MarkdownLinks

    def __new__(
        cls,
        elem: MarkdownElement,
        factory: ImGuiRendererFactory,
        *,
        links: MarkdownLinks,
    ) -> Self:
        self = super().__new__(cls, elem, factory)
        self._links = links
        return self

    @classmethod
    def bound_to(
        cls, links: MarkdownLinks
    ) -> Callable[[MarkdownElement, ImGuiRendererFactory], Self]:
        """Return the ``(elem, factory)`` adapter that routes clicks to ``links``."""
        return lambda elem, factory: cls(elem, factory, links=links)

    def _paint_widget(self) -> None:
        """Render the markdown block."""
        MarkdownRenderer(self._links).render(self._elem, self._factory.popups.scene)
