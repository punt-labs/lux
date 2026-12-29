# pyright: reportMissingModuleSource=false
"""ImGuiMarkdownRenderer — Renderer-Protocol adapter for ``MarkdownElement``.

Paints through a per-paint ``MarkdownRenderer`` (which owns the ``rich_md``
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
    from punt_lux.display.markdown_host import MarkdownHost
    from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory

__all__ = ["ImGuiMarkdownRenderer"]


@final
class ImGuiMarkdownRenderer(LeafRenderer[MarkdownElement]):
    """Paint a MarkdownElement via MarkdownRenderer + the shared tooltip pass."""

    __slots__ = ("_host",)

    _host: MarkdownHost

    def __new__(
        cls,
        elem: MarkdownElement,
        factory: ImGuiRendererFactory,
        *,
        host: MarkdownHost,
    ) -> Self:
        self = super().__new__(cls, elem, factory)
        self._host = host
        return self

    @classmethod
    def bound_to(
        cls, host: MarkdownHost
    ) -> Callable[[MarkdownElement, ImGuiRendererFactory], Self]:
        """Return the ``(elem, factory)`` adapter that routes clicks to ``host``."""
        return lambda elem, factory: cls(elem, factory, host=host)

    def _paint_widget(self) -> None:
        """Render the markdown block."""
        MarkdownRenderer(self._host).render(
            self._elem, self._factory.popups.scene, self._factory.widget_state
        )
