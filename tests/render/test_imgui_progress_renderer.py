"""The progress label is centred on the bar, never drawn at the fill edge."""

from __future__ import annotations

from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest

from punt_lux.display.markdown_links import MarkdownLinks
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.progress import (
    _SHADOW_COLOR,
    ImGuiProgressRenderer,
)
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.elements.progress import ProgressElement

CHAR_PX = 8.0
BAR_MIN = (100.0, 20.0)
BAR_MAX = (300.0, 40.0)
TEXT_PX = 14.0
FRAME_PAD = 4.0


def _no_emit(_msg: object) -> None:
    """No-op Display-tier emit."""


def _text_size(text: str) -> SimpleNamespace:
    """Return the fixed-pitch size of ``text``."""
    return SimpleNamespace(x=CHAR_PX * len(text), y=TEXT_PX)


def _imgui_double() -> MagicMock:
    """Return an imgui double with a 200px-wide bar and fixed-pitch text."""
    imgui = MagicMock()
    imgui.get_item_rect_min.return_value = SimpleNamespace(x=BAR_MIN[0], y=BAR_MIN[1])
    imgui.get_item_rect_max.return_value = SimpleNamespace(x=BAR_MAX[0], y=BAR_MAX[1])
    imgui.calc_text_size.side_effect = _text_size
    imgui.get_style.return_value = SimpleNamespace(
        frame_padding=SimpleNamespace(x=FRAME_PAD, y=3.0)
    )
    return imgui


def _paint(monkeypatch: pytest.MonkeyPatch, fraction: float, label: str) -> MagicMock:
    """Paint a bar and return the draw list the label was drawn on."""
    imgui = _imgui_double()
    monkeypatch.setattr("punt_lux.display.renderers.imgui.progress.imgui", imgui)
    factory = ImGuiRendererFactory(
        widget_state=WidgetState(TableStates()),
        popups=PopupLedger(),
        texture_cache=TextureCache(),
        emit=_no_emit,
        markdown_links=MarkdownLinks.detached(),
    )
    elem = ProgressElement(id="p", fraction=fraction, label=label)
    ImGuiProgressRenderer(elem, factory)._paint_widget()
    return imgui


def _draw(imgui: MagicMock) -> MagicMock:
    draw: MagicMock = imgui.get_window_draw_list.return_value
    return draw


@pytest.mark.parametrize("fraction", [0.0, 0.25, 0.5, 0.75, 1.0])
def test_label_is_centred_on_the_bar_at_any_fraction(
    monkeypatch: pytest.MonkeyPatch, fraction: float
) -> None:
    label = "Step 3/4"
    draw = _draw(_paint(monkeypatch, fraction, label))
    pos = draw.add_text.call_args_list[-1].args[0]
    assert (pos.x + CHAR_PX * len(label) / 2, pos.y + TEXT_PX / 2) == (
        (BAR_MIN[0] + BAR_MAX[0]) / 2,
        (BAR_MIN[1] + BAR_MAX[1]) / 2,
    )


def test_shadow_is_drawn_before_the_text_offset_by_one_pixel(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    draw = _draw(_paint(monkeypatch, 0.5, "Step 3/4"))
    shadow, text = draw.add_text.call_args_list
    assert (
        (shadow.args[0].x - text.args[0].x, shadow.args[0].y - text.args[0].y),
        shadow.args[1],
        shadow.args[2],
        text.args[2],
    ) == ((1.0, 1.0), _SHADOW_COLOR, "Step 3/4", "Step 3/4")


def test_bar_itself_draws_no_overlay(monkeypatch: pytest.MonkeyPatch) -> None:
    # imgui's own overlay is placed at the fill edge, which straddles the colours.
    imgui = _paint(monkeypatch, 0.75, "Step 3/4")
    assert imgui.progress_bar.call_args.args[2] == ""


def test_label_wider_than_the_bar_is_clipped_to_the_bar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # add_text clips only to the window, so an over-long label would spill onto
    # neighbouring widgets without an explicit clip rect.
    label = "x" * 60
    assert CHAR_PX * len(label) > BAR_MAX[0] - BAR_MIN[0]
    draw = _draw(_paint(monkeypatch, 0.5, label))
    clip = [c for c in draw.method_calls if c[0] != "add_text"]
    texts = [c for c in draw.method_calls if c[0] == "add_text"]
    pushed = clip[0].args
    assert [c[0] for c in draw.method_calls] == [
        "push_clip_rect",
        "add_text",
        "add_text",
        "pop_clip_rect",
    ]
    assert len(texts) == 2
    assert [(v.x, v.y) for v in pushed[:2]] == [BAR_MIN, BAR_MAX]
    assert clip[0].kwargs == {"intersect_with_current_clip_rect": True}


@pytest.mark.parametrize(
    ("fraction", "expected"),
    [(0.0, "0%"), (0.29, "29%"), (0.5, "50%"), (0.57, "57%"), (7 / 24, "29%")],
)
def test_label_falls_back_to_rounded_percentage(
    monkeypatch: pytest.MonkeyPatch, fraction: float, expected: str
) -> None:
    draw = _draw(_paint(monkeypatch, fraction, ""))
    assert draw.add_text.call_args_list[-1].args[2] == expected


@pytest.mark.parametrize(
    ("fraction", "expected"),
    [
        (0.125, "13%"),
        (0.375, "38%"),
        (0.625, "63%"),
        (0.875, "88%"),
        (0.005, "1%"),
    ],
)
def test_percentage_rounds_half_up(
    monkeypatch: pytest.MonkeyPatch, fraction: float, expected: str
) -> None:
    draw = _draw(_paint(monkeypatch, fraction, ""))
    assert draw.add_text.call_args_list[-1].args[2] == expected


def test_long_label_keeps_its_start_inside_the_bar(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    label = "y" * 30
    assert CHAR_PX * len(label) > BAR_MAX[0] - BAR_MIN[0]
    draw = _draw(_paint(monkeypatch, 0.5, label))
    pos = draw.add_text.call_args_list[-1].args[0]
    assert pos.x == BAR_MIN[0] + FRAME_PAD
