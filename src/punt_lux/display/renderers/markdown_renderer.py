# pyright: reportUnknownMemberType=false, reportMissingModuleSource=false
"""Renderer for MarkdownElement via rich_md.

Graceful degradation: when ``imgui_bundle.rich_md`` is missing the
renderer falls back to ``imgui.text_unformatted`` so the renderers
package stays importable on stripped-down imgui-bundle builds.  Without
the fallback, a missing submodule cascades through
``element_renderer.py`` and crashes ``server.py`` at startup.
"""

from __future__ import annotations

from types import ModuleType
from typing import TYPE_CHECKING, Self

from imgui_bundle import imgui

from punt_lux.display.markdown_body import MarkdownBody
from punt_lux.display.markdown_gap import MarkdownGap
from punt_lux.display.markdown_width import MarkdownWidth
from punt_lux.wire.model.elements.markdown import MarkdownElement

if TYPE_CHECKING:
    from punt_lux.display.markdown_host import MarkdownHost
    from punt_lux.wire.model.hub_scoped_key import HubScopedKey

__all__ = ["MarkdownRenderer"]


# Lazy submodule load — see SpinnerRenderer for the same rationale.
# _rich_md: ModuleType | None — None means "submodule unavailable; use
# the plain-text fallback".
_rich_md: ModuleType | None
try:
    from imgui_bundle import rich_md as _rich_md_mod
except ImportError:
    _rich_md = None
else:
    _rich_md = _rich_md_mod


class MarkdownRenderer:
    """Render a MarkdownElement using the rich_md context its dialect asks for."""

    _host: MarkdownHost

    def __new__(cls, host: MarkdownHost) -> Self:
        self = super().__new__(cls)
        self._host = host
        return self

    def render(self, elem: MarkdownElement, scene: HubScopedKey) -> None:
        if _rich_md is None:
            imgui.text_unformatted(elem.content)
            return
        features = elem.features
        MarkdownWidth(elem.content, has_contents=features.has_contents).reserve()
        gap = MarkdownGap()
        gap.above()
        imgui.push_text_wrap_pos(0.0)
        _rich_md.push_selectable_text(features.selectable)
        try:
            with (
                self._host.links.painting(elem, scene),
                self._host.contexts.using(features.dialect, features.fenced),
            ):
                MarkdownBody(elem).paint()
        finally:
            _rich_md.pop_selectable_text()
            imgui.pop_text_wrap_pos()
        gap.below()
