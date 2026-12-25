"""ImGuiStyleWriter: a theme sets every ImGui colour, so none is left from another."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.theme.lux_theme import LuxTheme
from punt_lux.display.theme.style_writer import ImGuiStyleWriter
from punt_lux.display.theme.worn_palette import WornPalette

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def context() -> Iterator[None]:
    held = imgui.get_current_context()
    created = imgui.create_context()
    imgui.set_current_context(created)
    yield
    imgui.destroy_context(created)
    imgui.set_current_context(held)
    WornPalette.wear(LuxTheme.dark().palette)


def _colours() -> list[tuple[float, ...]]:
    style = imgui.get_style()
    out: list[tuple[float, ...]] = []
    for index in range(imgui.Col_.count.value):
        c = style.color_(index)
        out.append((c.x, c.y, c.z, c.w))
    return out


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_every_colour_is_written(theme: LuxTheme) -> None:
    style = imgui.get_style()
    unset = (0.123, 0.456, 0.789, 0.5)
    for index in range(imgui.Col_.count.value):
        style.set_color_(index, imgui.ImVec4(*unset))

    ImGuiStyleWriter(imgui).write(theme)

    for name in imgui.Col_:
        if name is not imgui.Col_.count:
            assert _colours()[name.value] != pytest.approx(unset), name.name
    assert WornPalette.current() == theme.palette


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_surfaces_are_opaque_and_corners_square(theme: LuxTheme) -> None:
    ImGuiStyleWriter(imgui).write(theme)

    style = imgui.get_style()
    for surface in (
        imgui.Col_.window_bg,
        imgui.Col_.popup_bg,
        imgui.Col_.title_bg,
        imgui.Col_.title_bg_active,
        imgui.Col_.menu_bar_bg,
    ):
        assert style.color_(surface).w == 1.0
    assert (style.window_rounding, style.frame_rounding, style.tab_rounding) == (
        0.0,
        0.0,
        0.0,
    )


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_control_edges_are_drawn_in_the_control_colour(theme: LuxTheme) -> None:
    ImGuiStyleWriter(imgui).write(theme)

    edge = _colours()[imgui.Col_.border.value]

    assert edge == pytest.approx(theme.palette.control.as_tuple())


@pytest.mark.usefixtures("context")
@pytest.mark.parametrize("theme", LuxTheme.offered(), ids=lambda t: t.name)
def test_what_lies_behind_a_dialog_is_dimmed_with_black(theme: LuxTheme) -> None:
    ImGuiStyleWriter(imgui).write(theme)

    for name in (imgui.Col_.modal_window_dim_bg, imgui.Col_.nav_windowing_dim_bg):
        assert _colours()[name.value] == pytest.approx((0.0, 0.0, 0.0, 0.28))
