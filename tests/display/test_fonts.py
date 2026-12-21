"""UI discovery must not prevent the bundled terminal font from loading."""

from __future__ import annotations

from typing import TYPE_CHECKING
from unittest.mock import patch

import pytest

from punt_lux.display.fonts import FontLoader

if TYPE_CHECKING:
    from imgui_bundle.hello_imgui import FontLoadingParams

# ImGuiFreeTypeLoaderFlags_ForceAutoHint: FreeType's own hinter, not the font's.
FORCE_AUTO_HINT = 1 << 2


@pytest.mark.parametrize("primary", [None, "/fonts/ui.ttf"])
def test_terminal_font_loads_with_or_without_a_system_ui_font(
    primary: str | None,
) -> None:
    with (
        patch.object(FontLoader, "_find", return_value=(primary, [])),
        patch("imgui_bundle.hello_imgui.load_font") as load_ui,
        patch.object(FontLoader, "_load_terminal_font") as load_terminal,
    ):
        FontLoader().load()
    load_terminal.assert_called_once_with()
    # the primary face and Inter Bold for table headers
    assert load_ui.call_count == (0 if primary is None else 2)


def test_ui_fallbacks_load_before_the_independent_terminal_font() -> None:
    events: list[str] = []

    def record_ui_font(path: str, *_args: object) -> None:
        events.append(path)

    with (
        patch.object(FontLoader, "_find", return_value=("ui.ttf", ["symbols.ttf"])),
        patch(
            "imgui_bundle.hello_imgui.load_font",
            side_effect=record_ui_font,
        ),
        patch.object(
            FontLoader, "_load_terminal_font", side_effect=lambda: events.append("mono")
        ),
    ):
        FontLoader().load()
    assert events == ["ui.ttf", "symbols.ttf", str(FontLoader.BOLD), "mono"]


def test_every_ui_font_is_loaded_with_forced_auto_hinting() -> None:
    flags: list[int] = []

    def record_flags(_path: str, _size: float, params: FontLoadingParams) -> None:
        flags.append(params.font_config.font_loader_flags)

    with (
        patch.object(FontLoader, "_find", return_value=("ui.ttf", ["symbols.ttf"])),
        patch("imgui_bundle.hello_imgui.load_font", side_effect=record_flags),
        patch.object(FontLoader, "_load_terminal_font"),
    ):
        FontLoader().load()
    assert flags == [FORCE_AUTO_HINT] * 3


def test_interface_and_markdown_body_are_10_5_points_in_pixels_per_platform() -> None:
    # 10.5 pt at 96 per inch on Linux; macOS draws points as pixels.
    assert FontLoader.BODY_SIZES == {"Darwin": 13.0, "Linux": 14.0}
    assert FontLoader.BODY_SIZES["Linux"] == 10.5 * 96 / 72


@pytest.mark.parametrize("system", ["Darwin", "Linux"])
def test_the_interface_face_is_the_packaged_inter_with_dejavu_symbols_merged(
    system: str,
) -> None:
    with patch("platform.system", return_value=system):
        primary, merged = FontLoader()._find()
    assert primary == str(FontLoader.INTER)
    assert merged[0] == str(FontLoader.SYMBOLS)


def test_the_terminal_font_keeps_its_pixel_size_without_the_old_zoom() -> None:
    from punt_lux.display.terminal.font import SIZE

    assert pytest.approx(14.0 * 1.1) == SIZE * 1.0
