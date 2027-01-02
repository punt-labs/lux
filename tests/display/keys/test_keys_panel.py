"""KeysPanel: opens, toggles, closes on Escape, lists the rows it was given."""

from __future__ import annotations

from imgui_bundle import imgui

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_layout import KeyLayout
from punt_lux.display.keys.keys_panel import KeysPanel
from punt_lux.display.keys.keys_table import KeysTable
from tests.menu_doubles import FakeImGui


def _panel(layout: KeyLayout | None = None) -> KeysPanel:
    layout = layout or KeyLayout.defaults(Platform.OTHER)
    return KeysPanel(KeysTable(layout.listing()))


def test_a_shut_panel_draws_nothing() -> None:
    imgui = FakeImGui()
    _panel().render(imgui)
    assert imgui.windows == ()


def test_shortcuts_fit_between_the_menu_and_dock_after_resize() -> None:
    context = imgui.create_context()
    try:
        io = imgui.get_io()
        io.set_ini_filename(None)
        io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
        panel = _panel()
        panel.open()
        for height in (800, 420):
            io.display_size = imgui.ImVec2(1200, height)
            for _ in range(6):
                imgui.new_frame()
                panel.render(imgui)
                imgui.render()
            window = imgui.internal.find_window_by_name("Keyboard shortcuts###keys")
            assert window is not None
            assert window.pos.y >= 30
            assert window.pos.y + window.size.y <= height - 30
            if height == 420:
                assert window.scroll_max.y > 0
    finally:
        imgui.destroy_context(context)


def test_opening_draws_one_window_and_raises_it_only_while_settling() -> None:
    panel, imgui = _panel(), FakeImGui()
    panel.open()
    for _ in range(6):
        panel.render(imgui)
    assert imgui.windows == ("Keyboard shortcuts",) * 6
    assert imgui.focus_requests == 3


def test_toggle_opens_then_closes() -> None:
    panel = _panel()
    panel.toggle()
    assert panel.is_open
    panel.toggle()
    assert not panel.is_open


def test_escape_closes_the_panel() -> None:
    panel, imgui = _panel(), FakeImGui()
    panel.open()
    imgui.press_escape()
    panel.render(imgui)
    assert not panel.is_open
    assert imgui.open_windows == 0


def test_the_close_button_closes_the_panel() -> None:
    panel, imgui = _panel(), FakeImGui()
    panel.open()
    imgui.click_close_button()
    panel.render(imgui)
    assert not panel.is_open


def test_it_lists_every_group_and_chord_from_the_layout() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"toggle-keys": "Mod+Alt+K"})
    panel, imgui = _panel(layout), FakeImGui()
    panel.open()
    panel.render(imgui)
    cells = [cell for row in imgui.table_rows for cell in row]
    for heading in ("Frames", "Focus", "Layout", "Display"):
        assert heading in cells
    assert "Ctrl+Shift+Alt+K" in cells
    assert "Ctrl+Shift+K" not in cells
    assert "Ctrl+Shift+N" in cells


def test_it_holds_the_centre_until_the_window_has_a_size() -> None:
    """ImGui centres by the window's size, which is unknown on the opening frame."""
    panel = _panel()
    imgui = FakeImGui()
    panel.open()
    for _ in range(6):
        panel.render(imgui)
    always = imgui.Cond_.always.value
    assert imgui.window_places == [((600.0, 400.0), (0.5, 0.5), always)] * 3


def test_every_opening_is_centred_again() -> None:
    panel = _panel()
    imgui = FakeImGui()
    for _ in range(2):
        panel.open()
        for _ in range(4):
            panel.render(imgui)
        panel.toggle()
        panel.render(imgui)
    assert len(imgui.window_places) == 6


def test_a_focused_panel_takes_a_close_and_shuts() -> None:
    panel, imgui = _panel(), FakeImGui()
    panel.open()
    panel.render(imgui)
    assert panel.take_close()
    assert not panel.is_open


def test_an_unfocused_panel_declines_a_close_and_stays() -> None:
    panel, imgui = _panel(), FakeImGui()
    panel.open()
    imgui.focus_elsewhere()
    panel.render(imgui)
    assert not panel.take_close()
    assert panel.is_open


def test_a_shut_panel_declines_a_close() -> None:
    assert not _panel().take_close()


def test_escape_leaves_the_panel_open_while_another_frame_has_focus() -> None:
    panel, imgui = _panel(), FakeImGui()
    panel.open()
    imgui.focus_elsewhere()
    imgui.press_escape()
    panel.render(imgui)
    assert panel.is_open


def test_it_stays_in_front_of_a_tile_that_takes_focus() -> None:
    panel, imgui = _panel(), FakeImGui()
    panel.open()
    for _ in range(6):
        panel.render(imgui)
    assert imgui.display_front_lifts == 6
