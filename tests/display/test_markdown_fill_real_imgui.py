"""A filling source listing takes the height its pane has left and scrolls inside."""

from __future__ import annotations

from typing import TYPE_CHECKING

import imgui_bundle
import pytest
from imgui_bundle import imgui

from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator, Mapping

_LONG = "```python\n" + "".join(f"x{n} = {'y' * 200}\n" for n in range(300)) + "```"
_SIZE = (600, 500)


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    imgui_bundle.rich_md.initialize_markdown(imgui_bundle.rich_md.MarkdownOptions())
    imgui_bundle.rich_md.get_font_loader_function()()
    yield popups
    imgui_bundle.rich_md.de_initialize_markdown()
    popups.destroy()


def _listing(content: str, *, fill: bool) -> dict[str, object]:
    spec: dict[str, object] = {"kind": "markdown", "id": "src", "content": content}
    return spec | ({"fill": True} if fill else {})


def _show(display: RealImguiPopups, *specs: Mapping[str, object]) -> None:
    display.show_wire("f", *specs, size=_SIZE)
    display.frames(10)


def _editors(display: RealImguiPopups) -> list[imgui.internal.Window]:
    """Return the child windows code is drawn in, filling or not."""
    wanted = (
        imgui.WindowFlags_.child_window.value
        | imgui.WindowFlags_.horizontal_scrollbar.value
    )
    return [
        w
        for w in display.windows_back_to_front()
        if w.flags & wanted == wanted and "##split-" not in w.name.rsplit("/", 1)[-1]
    ]


def test_a_listing_ends_where_its_frame_ends(display: RealImguiPopups) -> None:
    _show(display, _listing(_LONG, fill=True))

    frame, [editor] = display.frame_window("f"), _editors(display)

    bottom = frame.pos.y + frame.size.y
    assert bottom - 24.0 <= editor.pos.y + editor.size.y <= bottom
    assert frame.scroll_max.y == 0.0


def test_a_listing_scrolls_by_line_and_sideways(display: RealImguiPopups) -> None:
    _show(display, _listing(_LONG, fill=True))

    [editor] = _editors(display)

    assert editor.scroll_max.y > 0.0
    assert editor.scroll_max.x > 0.0


def test_a_listing_takes_what_the_lines_above_it_leave(
    display: RealImguiPopups,
) -> None:
    above = {"kind": "text", "id": "path", "content": "src/main.py"}
    _show(display, above, _listing(_LONG, fill=True))

    frame, [editor] = display.frame_window("f"), _editors(display)

    assert editor.pos.y + editor.size.y <= frame.pos.y + frame.size.y
    assert frame.scroll_max.y == 0.0


def test_a_short_listing_still_fills_its_pane(display: RealImguiPopups) -> None:
    _show(display, _listing("```\none line\n```", fill=True))

    [editor] = _editors(display)

    assert editor.size.y > 400.0


def test_a_listing_without_fill_keeps_its_own_height(
    display: RealImguiPopups,
) -> None:
    _show(display, _listing("```\none line\n```", fill=False))

    [editor] = _editors(display)

    assert editor.size.y < 100.0


def test_prose_ignores_fill(display: RealImguiPopups) -> None:
    _show(display, _listing("Words first.\n\n```\none line\n```", fill=True))

    [editor] = _editors(display)

    assert editor.size.y < 100.0


def test_a_listing_fills_the_side_of_a_split_it_ends(
    display: RealImguiPopups,
) -> None:
    halves = [
        {"kind": "text", "id": "tree", "content": "tree"},
        {
            "kind": "group",
            "id": "side",
            "layout": "rows",
            "children": [
                {"kind": "text", "id": "path", "content": "src/main.py"},
                _listing(_LONG, fill=True),
            ],
        },
    ]
    split = {
        "kind": "group",
        "id": "files",
        "layout": "columns",
        "split_ratio": 0.28,
        "children": halves,
    }
    _show(display, split)

    [editor] = _editors(display)

    frame = display.frame_window("f")
    bottom = frame.pos.y + frame.size.y
    assert bottom - 32.0 <= editor.pos.y + editor.size.y <= bottom
    assert frame.scroll_max.y == 0.0
    assert editor.parent_window.scroll_max.y == 0.0
