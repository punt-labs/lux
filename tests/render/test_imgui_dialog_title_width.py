"""A dialog popup is never narrower than its title."""

from __future__ import annotations

import pytest

from punt_lux.display.renderers.imgui.dialog import ImGuiDialogRenderer
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.title_bar_width import TitleBarWidth
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.elements.dialog import DialogElement
from tests.render.imgui_metrics_double import (
    CHAR_PX,
    FONT_PX,
    FRAME_PAD,
    INNER_SPACING,
    imgui_with_metrics,
)


def _no_emit(_msg: object) -> None:
    """No-op Display-tier emit."""


def _requested_min_width(monkeypatch: pytest.MonkeyPatch, title: str) -> float:
    imgui = imgui_with_metrics()
    monkeypatch.setattr("punt_lux.display.renderers.imgui.dialog.imgui", imgui)
    factory = ImGuiRendererFactory(
        widget_state=WidgetState(), texture_cache=TextureCache(), emit=_no_emit
    )

    ImGuiDialogRenderer(DialogElement(id="dlg", title=title), factory).begin()

    imgui.set_next_window_size_constraints.assert_called_once()
    min_size, _max_size = imgui.set_next_window_size_constraints.call_args.args
    return float(min_size[0])


def test_dialog_popup_is_at_least_as_wide_as_its_title(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    title = "Delete file?"
    assert _requested_min_width(monkeypatch, title) >= CHAR_PX * len(title)


def test_dialog_popup_width_leaves_room_for_close_button_and_padding(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    title = "Delete file?"
    expected = CHAR_PX * len(title) + FONT_PX + INNER_SPACING + 2 * FRAME_PAD
    assert _requested_min_width(monkeypatch, title) == expected


def test_longer_title_requests_wider_popup(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    short = _requested_min_width(monkeypatch, "OK?")
    long = _requested_min_width(monkeypatch, "Delete every file in this folder?")
    assert long > short


def test_dialog_width_ceiling_stays_unbounded(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    imgui = imgui_with_metrics()
    monkeypatch.setattr("punt_lux.display.renderers.imgui.dialog.imgui", imgui)
    factory = ImGuiRendererFactory(
        widget_state=WidgetState(), texture_cache=TextureCache(), emit=_no_emit
    )

    ImGuiDialogRenderer(DialogElement(id="dlg", title="T"), factory).begin()

    _min, max_size = imgui.set_next_window_size_constraints.call_args.args
    assert max_size == (imgui.FLT_MAX, imgui.FLT_MAX)


def test_title_bar_width_sums_text_button_and_padding() -> None:
    width = TitleBarWidth(
        text_width=100.0,
        close_button_width=14.0,
        frame_padding_x=4.0,
        inner_spacing_x=4.0,
    )
    assert width.minimum() == 126.0


@pytest.mark.parametrize("field", ["text_width", "close_button_width"])
def test_title_bar_width_rejects_negative_measurements(field: str) -> None:
    kwargs: dict[str, float] = {
        "text_width": 1.0,
        "close_button_width": 1.0,
        "frame_padding_x": 1.0,
        "inner_spacing_x": 1.0,
    }
    kwargs[field] = -1.0
    with pytest.raises(ValueError, match=field):
        TitleBarWidth(**kwargs)
