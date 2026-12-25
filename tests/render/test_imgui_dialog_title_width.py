"""A dialog popup is never narrower than its title."""

from __future__ import annotations

import math
from unittest.mock import MagicMock

import pytest

from punt_lux.display.markdown_host import MarkdownHost
from punt_lux.display.renderers.imgui.dialog import ImGuiDialogRenderer
from punt_lux.display.renderers.imgui.factory import ImGuiRendererFactory
from punt_lux.display.renderers.imgui.popup_arbiter import PopupArbiter
from punt_lux.display.renderers.imgui.title_bar_width import TitleBarWidth
from punt_lux.display.replica.popup_ledger import PopupLedger
from punt_lux.display.replica.table_states import TableStates
from punt_lux.display.replica.widget_state import WidgetState
from punt_lux.display.texture_cache import TextureCache
from punt_lux.wire.model.elements.dialog import DialogElement
from tests.render.imgui_metrics_double import (
    CHAR_PX,
    FONT_PX,
    FRAME_PAD,
    INNER_SPACING,
    WINDOW_BORDER,
    install_imgui_metrics,
)


def _no_emit(_msg: object) -> None:
    """No-op Display-tier emit."""


def _factory() -> ImGuiRendererFactory:
    """Return a factory whose arbiter admits every popup, so no ImGui frame runs."""
    arbiter = MagicMock(spec=PopupArbiter)
    arbiter.admit.return_value = True
    factory = ImGuiRendererFactory(
        widget_state=WidgetState(TableStates()),
        popups=PopupLedger(),
        texture_cache=TextureCache(),
        emit=_no_emit,
        markdown_host=MarkdownHost.detached(),
    )
    factory._popups = arbiter
    return factory


def _requested_min_width(monkeypatch: pytest.MonkeyPatch, title: str) -> float:
    imgui = install_imgui_metrics(monkeypatch)
    factory = _factory()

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
    expected = (
        CHAR_PX * len(title) + FONT_PX + INNER_SPACING + 2 * (FRAME_PAD + WINDOW_BORDER)
    )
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
    imgui = install_imgui_metrics(monkeypatch)
    factory = _factory()

    ImGuiDialogRenderer(DialogElement(id="dlg", title="T"), factory).begin()

    _min, max_size = imgui.set_next_window_size_constraints.call_args.args
    assert max_size == (imgui.FLT_MAX, imgui.FLT_MAX)


def test_title_bar_width_sums_text_button_and_padding() -> None:
    width = TitleBarWidth(
        text_width=100.0,
        close_button_width=14.0,
        end_inset_x=4.0,
        inner_spacing_x=4.0,
    )
    assert width.minimum() == 126.0


def test_title_text_after_double_hash_is_not_measured(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # ImGui draws only the text before "##"; the popup must not widen for the rest.
    plain = _requested_min_width(monkeypatch, "Save")
    hashed = _requested_min_width(monkeypatch, "Save##some-long-hidden-suffix")
    assert hashed == plain


def test_measure_reads_live_font_and_style(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    install_imgui_metrics(monkeypatch)
    expected = CHAR_PX * 5 + FONT_PX + INNER_SPACING + 2 * (FRAME_PAD + WINDOW_BORDER)
    assert TitleBarWidth.measure("Hello").minimum() == expected


_FIELDS = ["text_width", "close_button_width", "end_inset_x", "inner_spacing_x"]


@pytest.mark.parametrize("bad", [-1.0, math.nan, math.inf, -math.inf])
@pytest.mark.parametrize("field", _FIELDS)
def test_title_bar_width_rejects_non_finite_or_negative(field: str, bad: float) -> None:
    kwargs: dict[str, float] = dict.fromkeys(_FIELDS, 1.0)
    kwargs[field] = bad
    with pytest.raises(ValueError, match=f"{field} must be finite non-negative"):
        TitleBarWidth(**kwargs)
