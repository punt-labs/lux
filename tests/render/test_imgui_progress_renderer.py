"""The progress label is centred on the bar, never drawn at the fill edge."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.progress import ImGuiProgressRenderer
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.elements.progress import ProgressElement

CHAR_PX = 8.0
BAR_MIN = (100.0, 20.0)
BAR_MAX = (300.0, 40.0)


def _no_emit(_msg: object) -> None:
    """No-op Display-tier emit."""


def _text_size(text: str) -> SimpleNamespace:
    """Return the fixed-pitch size of ``text``."""
    return SimpleNamespace(x=CHAR_PX * len(text), y=14.0)


def _imgui_double() -> MagicMock:
    """Return an imgui double with a 200px-wide bar and fixed-pitch text."""
    imgui = MagicMock()
    imgui.get_item_rect_min.return_value = SimpleNamespace(x=BAR_MIN[0], y=BAR_MIN[1])
    imgui.get_item_rect_max.return_value = SimpleNamespace(x=BAR_MAX[0], y=BAR_MAX[1])
    imgui.calc_text_size.side_effect = _text_size
    return imgui


def _paint(
    monkeypatch: pytest.MonkeyPatch, fraction: float, label: str
) -> tuple[MagicMock, float]:
    """Paint a bar and return the double and the x of the label's left edge."""
    imgui = _imgui_double()
    monkeypatch.setattr("punt_lux.display.renderers.imgui.progress.imgui", imgui)
    factory = ImGuiRendererFactory(
        widget_state=WidgetState(),
        popups=PopupLedger(),
        texture_cache=TextureCache(),
        emit=_no_emit,
    )
    elem = ProgressElement(id="p", fraction=fraction, label=label)
    ImGuiProgressRenderer(elem, factory)._paint_widget()
    label_calls = [
        c
        for c in imgui.get_window_draw_list.return_value.add_text.call_args_list
        if c.args[-1] == (label or f"{int(fraction * 100)}%")
    ]
    assert label_calls, "the label was never drawn over the bar"
    pos = label_calls[-1].args[0]
    return imgui, float(pos.x)


@pytest.mark.parametrize("fraction", [0.0, 0.25, 0.5, 0.75, 1.0])
def test_label_is_centred_on_the_bar_at_any_fraction(
    monkeypatch: pytest.MonkeyPatch, fraction: float
) -> None:
    label = "Step 3/4"
    _imgui, x = _paint(monkeypatch, fraction, label)
    centre = (BAR_MIN[0] + BAR_MAX[0]) / 2
    assert x + CHAR_PX * len(label) / 2 == centre


def test_bar_itself_draws_no_overlay(monkeypatch: pytest.MonkeyPatch) -> None:
    # imgui's own overlay is placed at the fill edge, which straddles the colours.
    imgui, _x = _paint(monkeypatch, 0.75, "Step 3/4")
    assert imgui.progress_bar.call_args.args[2] == ""


def test_label_falls_back_to_percentage(monkeypatch: pytest.MonkeyPatch) -> None:
    _imgui, x = _paint(monkeypatch, 0.5, "")
    centre = (BAR_MIN[0] + BAR_MAX[0]) / 2
    assert x + CHAR_PX * len("50%") / 2 == centre
