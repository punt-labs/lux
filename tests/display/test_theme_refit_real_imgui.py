"""Switching theme leaves a content-sized frame whole, through real ImGui."""

from __future__ import annotations

from typing import TYPE_CHECKING

import imgui_bundle
import pytest
from imgui_bundle import imgui

from punt_lux.display.theme.lux_theme import LuxTheme
from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

_NOTES = (
    "# Release 0.39\n\nThe **integration** check failed on one test.\n\n"
    "- Rebuild the wheels\n- Re-run `make test-integration`\n"
)
_FIRST, _SECOND = (theme.name for theme in LuxTheme.offered())


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    imgui_bundle.rich_md.initialize_markdown(imgui_bundle.rich_md.MarkdownOptions())
    imgui_bundle.rich_md.get_font_loader_function()()
    yield popups
    imgui_bundle.rich_md.de_initialize_markdown()
    popups.destroy()


def _show(display: RealImguiPopups) -> None:
    table: dict[str, object] = {
        "kind": "table",
        "id": "checks",
        "columns": ["Check", "Result", "Time"],
        "rows": [[f"check {i}", "passed", f"{i} s"] for i in range(5)],
    }
    notes: dict[str, object] = {"kind": "markdown", "id": "notes", "content": _NOTES}
    display.show_wire("release", table, notes, flags={"floating": True})
    display.frames(10)


def _sizes() -> tuple[float, ...]:
    """Return every size of the live style that moves content about."""
    style = imgui.get_style()
    pairs = (
        style.window_padding,
        style.frame_padding,
        style.item_spacing,
        style.item_inner_spacing,
        style.cell_padding,
    )
    return (
        style.indent_spacing,
        style.scrollbar_size,
        style.window_border_size,
        *(value for pair in pairs for value in (pair.x, pair.y)),
    )


def _fit(display: RealImguiPopups) -> tuple[bool, bool, tuple[int, int]]:
    window = display.frame_window("release")
    size = round(window.size.x), round(window.size.y)
    return window.scrollbar_x, window.scrollbar_y, size


@pytest.mark.parametrize(("before", "after"), [(_FIRST, _SECOND), (_SECOND, _FIRST)])
def test_a_theme_switch_neither_scrolls_nor_resizes_a_content_sized_frame(
    display: RealImguiPopups, before: str, after: str
) -> None:
    display.wear(before)
    _show(display)
    scroll_x, scroll_y, size = _fit(display)
    assert (scroll_x, scroll_y) == (False, False)
    sizes = _sizes()

    display.wear(after)
    display.frames(10)

    assert _sizes() == sizes  # why nothing has to be sized again
    assert _fit(display) == (False, False, size)
