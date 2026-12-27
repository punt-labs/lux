"""Lux > Fonts restyles the terminal, through the menus and file a person uses."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from imgui_bundle import immapp

from punt_lux.display import RenderLoop
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.display.window_chrome import WindowChrome
from punt_lux.display.window_settings import WindowSettings
from tests.menu_doubles import FakeImGui, MenuLine

if TYPE_CHECKING:
    from pathlib import Path


@pytest.fixture(autouse=True)
def settings_file(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """The settings file of a HOME of this test's own; no native window opens."""
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setattr(immapp, "run", MagicMock())
    fresh = MagicMock(side_effect=lambda: MagicMock())
    monkeypatch.setattr(DisplaySetup, "parameters", staticmethod(fresh))
    monkeypatch.setattr(DisplaySetup, "addons", MagicMock())
    monkeypatch.setattr(ImGuiStyleWriter, "write", MagicMock())
    monkeypatch.setattr(WindowSettings, "_glfw_window", MagicMock())
    monkeypatch.setattr(WindowChrome, "set_top_most", MagicMock())
    path = tmp_path / ".punt-labs" / "lux" / "display.toml"
    path.parent.mkdir(parents=True)
    return path


def _started() -> RenderLoop:
    display = RenderLoop("/tmp/test-lux-terminal-font-menu.sock")
    display.run()
    return display


def _click(display: RenderLoop, *labels: str) -> tuple[MenuLine, ...]:
    """Draw the menu bar, clicking ``labels``; return the lines drawn."""
    imgui = FakeImGui(labels)
    display._menus.render_bar(imgui)
    return imgui.lines


def _submenu(display: RenderLoop, name: str) -> list[MenuLine]:
    return [line for line in _click(display) if line.path == ("Lux", "Fonts", name)]


def _warnings(display: RenderLoop) -> list[str]:
    errors = display.query_router.handle_query("list_errors", {}).result
    assert errors is not None
    return [entry["message"] for entry in errors["errors"]]


def test_the_menu_offers_three_terminal_faces_and_marks_the_default() -> None:
    lines = _submenu(_started(), "Terminal")

    assert [(line.label, line.checked) for line in lines] == [
        ("JetBrains Mono", True),
        ("Inconsolata", False),
        ("System monospace", False),
    ]


def test_a_face_chosen_in_the_menu_is_marked_after_a_restart() -> None:
    _click(_started(), "Inconsolata")

    second = _submenu(_started(), "Terminal")

    assert [line.label for line in second if line.checked] == ["Inconsolata"]


def test_a_larger_terminal_size_is_kept_and_leaves_the_interface_size_alone() -> None:
    first = _started()
    [caption, *_rest] = _submenu(first, "Terminal size")
    interface = _submenu(first, "Interface size")[0].label
    points = float(caption.label.removesuffix(" pt"))

    first._settings.terminal_font.grow()

    second = _started()
    assert _submenu(second, "Terminal size")[0].label == f"{points + 1:g} pt"
    assert _submenu(second, "Interface size")[0].label == interface


@pytest.mark.parametrize(
    "line",
    [
        'terminal_face = "comic"',
        "terminal_face = 3",
        "terminal_size = 900",
        'terminal_size = "large"',
    ],
)
def test_a_bad_value_in_the_file_gives_the_default_and_one_warning(
    settings_file: Path, line: str
) -> None:
    settings_file.write_text(f"{line}\n")

    display = _started()

    [warning] = _warnings(display)
    assert "using the default" in warning
    assert _submenu(display, "Terminal")[0].checked
    assert display._settings.terminal_font.is_default_size
