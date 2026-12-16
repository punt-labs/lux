"""A modal popup is never narrower than its title, nor than its fixed floor."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.modal import ImGuiModalRenderer
from punt_lux.display.renderers.imgui.popup_arbiter import PopupArbiter
from punt_lux.display.renderers.imgui.title_bar_width import TitleBarWidth
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.elements.modal import ModalElement
from tests.render.imgui_metrics_double import install_imgui_metrics

if TYPE_CHECKING:
    import pytest


def _no_emit(_msg: object) -> None:
    """No-op Display-tier emit."""


def _requested_min_width(monkeypatch: pytest.MonkeyPatch, title: str) -> float:
    imgui = install_imgui_metrics(monkeypatch)
    arbiter = MagicMock(spec=PopupArbiter)
    arbiter.admit.return_value = True
    factory = ImGuiRendererFactory(
        widget_state=WidgetState(TableStates()),
        popups=PopupLedger(),
        texture_cache=TextureCache(),
        emit=_no_emit,
        markdown_links=MarkdownLinks.detached(),
    )
    factory._popups = arbiter

    ImGuiModalRenderer(ModalElement(id="m", title=title), factory).begin()

    min_size, _max_size = imgui.set_next_window_size_constraints.call_args.args
    return float(min_size[0])


def test_a_long_title_widens_the_modal_past_the_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    title = "Delete every file in this folder and all of its subfolders now?"
    requested = _requested_min_width(monkeypatch, title)
    assert requested == TitleBarWidth.measure(title).minimum()
    assert requested > ImGuiModalRenderer._MIN_WIDTH


def test_a_short_title_keeps_the_modal_at_its_floor(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    assert _requested_min_width(monkeypatch, "OK?") == ImGuiModalRenderer._MIN_WIDTH
