"""The Dock Frame and Undock Frame chords, on a real ImGui display."""

from __future__ import annotations

from typing import TYPE_CHECKING

from punt_lux.display.keys.chord import Platform
from punt_lux.display.keys.key_layout import KeyLayout

if TYPE_CHECKING:
    from tests.display_dock.dock_display import DockDisplay


def test_dock_chord_docks_the_selected_tile_only(dock_display: DockDisplay) -> None:
    dock_display.show("logs")
    dock_display.show("tests")

    dock_display.dock()

    assert dock_display.docked() == {"tests"}


def test_dock_chord_docks_a_floating_frame(dock_display: DockDisplay) -> None:
    dock_display.show("logs")
    dock_display.show("notes", floating=True)

    dock_display.dock()

    assert dock_display.docked() == {"notes"}


def test_undock_brings_back_the_frame_docked_last_with_focus(
    dock_display: DockDisplay,
) -> None:
    dock_display.show("logs")
    dock_display.show("tests")
    dock_display.show("build")
    dock_display.select("logs")
    dock_display.dock()
    dock_display.select("build")
    dock_display.dock()

    dock_display.undock()

    assert (dock_display.docked(), dock_display.selected()) == ({"logs"}, "build")
    assert dock_display.base.focused_window_name().endswith("\x1fbuild")


def test_undock_again_brings_back_the_one_before(dock_display: DockDisplay) -> None:
    dock_display.show("logs")
    dock_display.show("tests")
    dock_display.dock()
    dock_display.dock()

    dock_display.undock()
    dock_display.undock()

    assert dock_display.docked() == set()
    assert dock_display.selected() == "tests"


def test_undock_with_nothing_docked_changes_nothing(dock_display: DockDisplay) -> None:
    dock_display.show("logs")
    dock_display.show("tests")

    dock_display.undock()

    assert (dock_display.docked(), dock_display.selected()) == (set(), "tests")


def test_a_frame_floated_by_the_user_comes_back_floating(
    dock_display: DockDisplay,
) -> None:
    dock_display.show("logs")
    dock_display.show("tests")
    dock_display.base.layout._layout._toggle_float(dock_display.base.key("tests"))
    dock_display.base.frames(3)
    dock_display.dock()

    dock_display.undock()

    assert dock_display.is_floating("tests")


def test_a_declared_floating_frame_the_user_tiled_comes_back_tiled(
    dock_display: DockDisplay,
) -> None:
    dock_display.show("logs")
    dock_display.show("notes", floating=True)
    dock_display.base.layout._layout._toggle_float(dock_display.base.key("notes"))
    dock_display.base.frames(3)
    dock_display.dock()

    dock_display.undock()

    assert not dock_display.is_floating("notes")


def test_a_frame_docked_without_the_chord_counts_in_the_order(
    dock_display: DockDisplay,
) -> None:
    dock_display.show("logs")
    dock_display.show("tests")
    scenes = dock_display.base._server._scenes
    dock_display.select("logs")
    dock_display.dock()
    scenes.minimize("tests")
    dock_display.base.frames(3)

    dock_display.undock()

    assert dock_display.docked() == {"logs"}


def test_a_frame_closed_or_undocked_elsewhere_leaves_the_order(
    dock_display: DockDisplay,
) -> None:
    for frame in ("logs", "tests", "build"):
        dock_display.show(frame)
    for _ in range(3):
        dock_display.dock()
    scenes = dock_display.base._server._scenes
    dock_display.base.dispose_frame("logs")
    scenes.raise_frame("tests")
    dock_display.base.frames(3)

    dock_display.undock()

    assert dock_display.docked() == set()
    assert dock_display.selected() == "build"


def test_dock_does_nothing_while_the_keys_panel_has_focus(
    dock_display: DockDisplay,
) -> None:
    dock_display.show("logs")
    dock_display.base._server._keys.open_panel()
    dock_display.base.frames(5)

    dock_display.dock()

    assert dock_display.docked() == set()


def test_dock_and_undock_work_with_tile_frames_off(
    dock_display: DockDisplay,
) -> None:
    dock_display.show("logs")
    dock_display.show("tests")
    dock_display.base.layout.toggle_tiling()
    dock_display.base.frames(3)
    dock_display.select("tests")

    dock_display.dock()
    docked = dock_display.docked()
    dock_display.undock()

    assert (docked, dock_display.docked(), dock_display.selected()) == (
        {"tests"},
        set(),
        "tests",
    )


def test_the_keys_panel_lists_both_and_a_keymap_file_changes_them() -> None:
    layout = KeyLayout.requested(Platform.OTHER, {"undock-frame": "Mod+U"})

    shown = {e.label: e.chord for g in layout.listing() for e in g.entries}

    assert (shown["Dock Frame"], shown["Undock Frame"]) == (
        "Ctrl+Shift+Alt+S",
        "Ctrl+Shift+U",
    )
