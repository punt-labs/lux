"""The frame-info popup and tooltips wear the menus' border, not a field's edge."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.menus.open_popup import OpenFrame
from punt_lux.display.theme.worn_palette import WornPalette
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.theme.palette import Rgba


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    popups.wear("light")
    yield popups
    popups.destroy()


def _hovered(_flags: int = 0) -> bool:
    """Report every item hovered, so its tooltip shows without a pointer."""
    return True


def _colours(name_start: str) -> set[int]:
    context = imgui.get_current_context()
    assert context is not None
    found: set[int] = set()
    for window in context.windows:
        if window.name.startswith(name_start):
            data = window.draw_list.vtx_buffer
            found |= {data[n].col for n in range(data.size())}
    assert found, name_start
    return found


def _packed(colour: Rgba) -> int:
    return imgui.get_color_u32(colour.as_tuple())


def _assert_menu_edge(window: str) -> None:
    painted = _colours(window)
    assert _packed(WornPalette.current().border) in painted
    assert _packed(WornPalette.current().control) not in painted


def test_the_frame_info_popup_has_the_menus_border(
    display: RealImguiPopups,
) -> None:
    display.show_text("f")
    display.frames(3)
    frame = OpenFrame("f", display.key("f").hub)

    display.info_popup.open_for(frame, (("Client", "lux"),), (100.0, 100.0))
    display.frames(3)

    _assert_menu_edge("##Popup")


@pytest.mark.parametrize("kind", ["checkbox", "text"])
def test_a_tooltip_has_the_menus_border(
    display: RealImguiPopups, monkeypatch: pytest.MonkeyPatch, kind: str
) -> None:
    monkeypatch.setattr(imgui, "is_item_hovered", _hovered)
    spec = {"kind": kind, "id": "x", "tooltip": "Sends the report"}
    spec |= {"label": "notify"} if kind == "checkbox" else {"content": "report"}

    display.show_wire("f", spec)
    display.frames(4)

    _assert_menu_edge("##Tooltip")
