"""A font this machine lacks or cannot read never stops the Display."""

from __future__ import annotations

from types import SimpleNamespace
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import pytest
from imgui_bundle import imgui, immapp

from punt_lux.display import RenderLoop
from punt_lux.display.fonts import FontLoader
from punt_lux.display.interface_face import InterfaceFace
from punt_lux.display.interface_font import InterfaceFont
from punt_lux.display.settings import SettingsStore
from punt_lux.display.setup import DisplaySetup
from punt_lux.display.terminal.font import TerminalFont
from punt_lux.display.typeface import FaceFiles
from tests.display.terminal.live_font import kept_font

if TYPE_CHECKING:
    from collections.abc import Iterator
    from pathlib import Path

    from punt_lux.display.display_log import ErrorSeverity

__all__ = ["kept_font"]

_INTER = InterfaceFace.named("inter").files.regular.path
_STYLES = ("Regular.ttf", "Bold.ttf", "Italic.ttf", "BoldItalic.ttf")
_BREAKS = ("corrupt", "empty", "unreadable")

type _Report = tuple[ErrorSeverity, str]


def _break(path: Path, how: str) -> None:
    if how == "corrupt":
        path.write_bytes(b"not a font" * 500)
    elif how == "empty":
        path.write_bytes(b"")
    else:
        path.chmod(0)


@pytest.fixture
def system(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> Path:
    """A system sans of four good files, in a directory a test may break."""
    directory = tmp_path / "system-sans"
    directory.mkdir()
    for name in _STYLES:
        (directory / name).write_bytes(_INTER.read_bytes())
    family = FaceFiles.in_directory(directory, *_STYLES)
    for families in ("_SYSTEM_MACOS", "_SYSTEM_LINUX"):
        monkeypatch.setattr(InterfaceFace, families, (family,))
    return directory


@pytest.fixture
def reports() -> list[_Report]:
    return []


@pytest.fixture
def font(
    monkeypatch: pytest.MonkeyPatch, kept_font: None, reports: list[_Report]
) -> Iterator[InterfaceFont]:
    """An interface font over an empty atlas, not loaded yet."""
    for held in ("face", "code", "size"):
        monkeypatch.setattr(FontLoader, held, getattr(FontLoader, held))
    context = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    TerminalFont.clear()
    made = InterfaceFont.from_store(SettingsStore())
    made.report_to(lambda severity, text, _context: reports.append((severity, text)))
    yield made
    imgui.destroy_context(context)


def _frame(font: InterfaceFont) -> None:
    font.follow()
    imgui.get_io().delta_time = 1 / 60
    imgui.new_frame()
    imgui.text("Interface")
    with FontLoader.header_face():
        imgui.text("Header")
    imgui.render()


@pytest.mark.parametrize("how", _BREAKS)
@pytest.mark.parametrize("style", _STYLES)
def test_a_broken_file_leaves_the_face_in_use_and_is_reported_once(
    font: InterfaceFont, system: Path, reports: list[_Report], how: str, style: str
) -> None:
    font.load()
    _frame(font)
    worn, fonts = FontLoader.face, len(imgui.get_io().fonts.fonts)
    _break(system / style, how)

    font.choose_face("system")
    for _ in range(3):
        _frame(font)

    [(severity, text)] = reports
    assert (severity, FontLoader.face) == ("error", worn)
    assert text.endswith(f"{system / style}; using Inter")
    assert len(imgui.get_io().fonts.fonts) == fonts


@pytest.mark.parametrize("how", _BREAKS)
def test_a_start_with_the_broken_face_saved_draws_in_inter(
    font: InterfaceFont, system: Path, reports: list[_Report], how: str
) -> None:
    font.choose_face("system")
    _break(system / "Regular.ttf", how)

    font.load()
    _frame(font)
    _frame(font)

    assert FontLoader.face is not None
    assert imgui.get_io().font_default == FontLoader.face.regular
    assert [severity for severity, _ in reports] == ["error"]
    assert font.face == "system"  # the choice is the person's, and stays


def test_a_face_that_works_again_can_be_chosen_again(
    font: InterfaceFont, system: Path, reports: list[_Report]
) -> None:
    font.load()
    inter = FontLoader.face
    _break(system / "Bold.ttf", "corrupt")
    font.choose_face("system")
    _frame(font)
    (system / "Bold.ttf").write_bytes(_INTER.read_bytes())

    font.choose_face("inter")
    _frame(font)
    font.choose_face("system")
    _frame(font)

    assert FontLoader.face is not inter
    assert len(reports) == 1


def test_a_saved_face_this_machine_lacks_is_one_warning(
    font: InterfaceFont, system: Path, reports: list[_Report]
) -> None:
    for name in _STYLES:
        (system / name).unlink()
    font.choose_face("system")

    font.load()
    _frame(font)

    assert reports == [
        ("warning", "System sans is not installed on this machine; using Inter")
    ]
    assert font.face == "system"


def test_no_interface_font_at_all_says_to_reinstall_and_still_paints(
    font: InterfaceFont,
    reports: list[_Report],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    gone = InterfaceFace("inter", "Inter", ())
    monkeypatch.setattr(InterfaceFace, "offered", classmethod(lambda _cls: (gone,)))

    font.load()
    _frame(font)

    assert FontLoader.face is None
    assert reports[-1] == ("error", "no interface font found; reinstall Lux")


def test_the_report_is_in_the_display_error_list(
    font: InterfaceFont,
    system: Path,
    monkeypatch: pytest.MonkeyPatch,
    tmp_path: Path,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    settings = tmp_path / ".punt-labs" / "lux" / "display.toml"
    settings.parent.mkdir(parents=True)
    settings.write_text('interface_face = "system"\n')
    _break(system / "Regular.ttf", "corrupt")
    params = SimpleNamespace(callbacks=SimpleNamespace(), app_window_params=MagicMock())
    monkeypatch.setattr(DisplaySetup, "parameters", staticmethod(lambda: params))
    monkeypatch.setattr(DisplaySetup, "addons", MagicMock())
    monkeypatch.setattr(immapp, "run", MagicMock())
    display = RenderLoop("/tmp/test-lux-broken-fonts.sock")

    display.run()
    params.callbacks.load_additional_fonts()

    errors = display.query_router.handle_query("list_errors", {}).result
    assert errors is not None
    [entry] = errors["errors"]
    assert entry["severity"] == "error"
    assert "Regular.ttf" in entry["message"]
