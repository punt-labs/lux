"""Text element paint path selection — display server routes Text via factory.

The display server's ``_render_framed_scene`` dispatches a ``TextElement``
through ``ImGuiRendererFactory`` rather than the legacy ``ElementRenderer``;
every other kind keeps the ``ElementRenderer`` path. This test asserts the
factory contract (which renderer it returns for a Text element) — the visual
tier (manual) covers the actual paint.
"""

from __future__ import annotations

import pytest

from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.text import ImGuiTextRenderer
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.agent_factory import agent_element_factory
from punt_lux.wire.model.elements.text import TextElement


def _emit(_msg: object) -> None:
    """Display-tier no-op emit (matches RenderLoop wiring)."""


@pytest.mark.integration
def test_decoded_text_routes_to_imgui_text_renderer() -> None:
    """A wire-decoded TextElement resolves to ImGuiTextRenderer via the factory.

    This is the integration the display server's render loop performs:
    decode the wire dict to a typed element, then ask the
    ``ImGuiRendererFactory`` for its adapter. The ``isinstance`` check on
    the result is exactly the guard ``_render_scene`` uses to choose the
    ImGui factory paint path.
    """
    factory = ImGuiRendererFactory(
        widget_state=WidgetState(TableStates()),
        popups=PopupLedger(),
        texture_cache=TextureCache(),
        emit=_emit,
        markdown_links=MarkdownLinks.detached(),
    )
    elem = agent_element_factory().element_from_dict(
        {"kind": "text", "id": "t1", "content": "Hello"}
    )
    assert isinstance(elem, TextElement)
    renderer = factory(elem)
    assert isinstance(renderer, ImGuiTextRenderer)
