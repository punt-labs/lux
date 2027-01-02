"""Exercise the native Hub connections panel with ImGui's input queue."""

from __future__ import annotations

from dataclasses import replace
from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.browser_pane import BrowserPane
from punt_lux.display.browser_rows import BrowserHub, BrowserItem, BrowserRoom
from punt_lux.display.hub_browser import HubBrowser
from punt_lux.display.live_context import LiveContext
from punt_lux.display.theme.lux_theme import LuxTheme

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.keys.display_keys import DisplayPanel
    from punt_lux.display.theme.palette import Rgba


_ITEM = BrowserItem("private-item", "Notes ## today", "Editor")
_NONE = BrowserRoom("private-none", None, "None", 0, (_ITEM,))
_ROOM = BrowserRoom("private-room", 17, "Research", 1, (_ITEM,))
_HUB = BrowserHub("private-hub", "north", "TLS", 0, 1, (_ROOM, _NONE))
_TITLE = "Hub connections###hub-connections"


@pytest.fixture
def display() -> Iterator[imgui.IO]:
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield io
    imgui.destroy_context(context)


def _frames(panel: DisplayPanel, count: int = 5) -> None:
    for _ in range(count):
        imgui.new_frame()
        panel.render(imgui)
        imgui.render()


def _press(panel: DisplayPanel, key: imgui.Key) -> None:
    for down in (True, False):
        imgui.get_io().add_key_event(key, down)
        _frames(panel, 2)


def _panes() -> list[imgui.internal.Window]:
    return sorted(
        (w for w in LiveContext().windows if w.name.startswith(_TITLE + "/")),
        key=lambda w: w.pos.x,
    )


def _click(panel: DisplayPanel, x: float, y: float) -> None:
    imgui.get_io().add_mouse_pos_event(x, y)
    _frames(panel, 2)
    for down in (True, False):
        imgui.get_io().add_mouse_button_event(0, down)
        _frames(panel, 2)


def test_keyboard_refresh_and_local_copy(display: imgui.IO) -> None:
    hubs = (_HUB, replace(_HUB, key="private-2", label="south"))
    panel = HubBrowser(lambda: hubs, LuxTheme.dark)
    panel.open()
    _frames(panel)
    assert (panel.has_focus, panel.raised_at > 0) == (True, True)
    _press(panel, imgui.Key.down_arrow)
    _press(panel, imgui.Key.right_arrow)
    _press(panel, imgui.Key.down_arrow)
    hubs = (replace(hubs[1], rooms=(_NONE, _ROOM)), hubs[0])
    _frames(panel)
    window = imgui.internal.find_window_by_name(_TITLE)
    assert window is not None
    _click(panel, window.pos.x + window.size.x - 56, window.pos.y + window.size.y - 25)
    copied = imgui.get_clipboard_text()
    assert "south / None" in copied and "Notes ## today: Editor" in copied
    assert "private" not in copied
    _press(panel, imgui.Key.escape)
    assert not panel.has_focus and not panel.take_close()
    panel.open()
    _frames(panel)
    assert panel.take_close()


@pytest.mark.parametrize("theme", LuxTheme.offered())
def test_independent_scrolling_and_refresh(display: imgui.IO, theme: LuxTheme) -> None:
    items = tuple(replace(_ITEM, key=str(i)) for i in range(32))
    rooms = tuple(replace(_ROOM, key=str(i), items=items) for i in range(32))
    hubs = tuple(replace(_HUB, key=str(i), rooms=rooms) for i in range(32))
    panel = HubBrowser(lambda: hubs, lambda: theme)
    panel.open()
    _frames(panel)
    assert len(_panes()) == 3
    for pane in _panes():
        assert pane.scroll_max.y > 0 and pane.scroll.y == 0
        display.add_mouse_pos_event(pane.pos.x + 12, pane.pos.y + 30)
        _frames(panel)
        display.add_mouse_wheel_event(0, -1)
        _frames(panel)
        assert pane.scroll.y > 0
    before = [w.scroll.y for w in _panes()]
    hubs = tuple(replace(h, clients=42) for h in hubs)
    _frames(panel)
    assert [w.scroll.y for w in _panes()] == before
    _press(panel, imgui.Key.right_arrow)
    _press(panel, imgui.Key.right_arrow)
    _press(panel, imgui.Key.end)
    assert _panes()[2].scroll.y == _panes()[2].scroll_max.y


@pytest.mark.parametrize("scale", [1.25, 1.5])
@pytest.mark.parametrize("width", [320, 640])
def test_empty_snapshot_and_narrow_window(
    display: imgui.IO, scale: float, width: int
) -> None:
    display.display_size = imgui.ImVec2(width, 360)
    imgui.get_style().font_scale_main = scale
    hubs: tuple[BrowserHub, ...] = ()
    panel = HubBrowser(lambda: hubs, LuxTheme.light)
    panel.open()
    _frames(panel)
    _press(panel, imgui.Key.down_arrow)
    hubs = (replace(_HUB, label="longhost" * 20),)
    _frames(panel)
    window = imgui.internal.find_window_by_name(_TITLE)
    assert window is not None
    assert window.pos.x >= 0 and window.pos.x + window.size.x <= width
    assert window.size.y <= 360
    assert window.scroll_max.x == 0 and window.scroll_max.y == 0
    assert _panes()[2].pos.x + _panes()[2].size.x <= window.pos.x + window.size.x
    assert _panes()[0].scroll_max.y > 0
    assert all(w.scroll_max.x == 0 for w in _panes())
    room = BrowserPane.rooms(
        imgui, LuxTheme.light().palette, int(_panes()[1].size.x), ()
    )
    assert room.wrap >= imgui.calc_text_size("Room").x


def test_partial_row_is_revealed_by_arrow(display: imgui.IO) -> None:
    items = tuple(replace(_ITEM, key=str(i)) for i in range(12))
    hub = replace(_HUB, rooms=(replace(_ROOM, items=items),))
    panel = HubBrowser(lambda: (hub,), LuxTheme.dark)
    panel.open()
    _frames(panel)
    _press(panel, imgui.Key.right_arrow)
    _press(panel, imgui.Key.right_arrow)
    for _ in range(4):
        _press(panel, imgui.Key.down_arrow)
    assert _panes()[2].scroll.y > 0


def test_copy_removes_control_characters_and_uses_visible_fields() -> None:
    item = replace(_ITEM, title="one\nline", detail="\x1b[0m\x00two")
    assert replace(_ROOM, items=(item,)).details("north") == (
        "north / Research\none line:  [0m two"
    )
    assert "0 clients" in _HUB.summary()
    assert "unavailable" in replace(_HUB, clients=None).summary()


def test_resize_keeps_panel_inside_viewport(display: imgui.IO) -> None:
    panel = HubBrowser(lambda: (_HUB,), LuxTheme.light)
    panel.open()
    _frames(panel)
    display.display_size = imgui.ImVec2(640, 360)
    _frames(panel)
    window = imgui.internal.find_window_by_name(_TITLE)
    assert window is not None
    assert window.pos.x + window.size.x <= display.display_size.x
    assert window.pos.y + window.size.y <= display.display_size.y


def test_header_and_row_text_share_edges(
    display: imgui.IO, monkeypatch: pytest.MonkeyPatch
) -> None:
    edges: dict[str, tuple[float, float]] = {}
    draw = BrowserPane.text

    def record(
        pane: BrowserPane,
        origin: tuple[float, float],
        value: str,
        ink: Rgba,
        width: int = 0,
    ) -> None:
        edges[value] = origin[0], origin[0] + imgui.calc_text_size(value).x
        draw(pane, origin, value, ink, width)

    monkeypatch.setattr(BrowserPane, "text", record)
    panel = HubBrowser(lambda: (_HUB,), LuxTheme.light)
    panel.open()
    _frames(panel)
    assert edges["Hub"][0] == edges["north"][0]
    assert edges["#"][0] == edges["17"][0]
    assert edges["Room"][0] == edges["Research"][0] == edges["None"][0]
    assert edges["Frames"][1] == edges["1"][1] == edges["0"][1]
    assert edges["Contents"][0] == edges[_ITEM.title][0]
    assert "private" not in " ".join(edges)
