"""A wrapped table cell's lines follow each other, whatever its neighbours did."""

from __future__ import annotations

import itertools
from typing import TYPE_CHECKING

import imgui_bundle
import pytest
from imgui_bundle import imgui

from tests.display.real_imgui_popups import RealImguiPopups

if TYPE_CHECKING:
    from collections.abc import Iterator

_PLAIN = "alpha beta gamma delta epsilon zeta eta theta iota kappa lambda mu " * 2
_LONG = "partly superseded by the other decision and more besides that one " * 2


@pytest.fixture
def display(monkeypatch: pytest.MonkeyPatch) -> Iterator[RealImguiPopups]:
    popups = RealImguiPopups(monkeypatch)
    imgui_bundle.rich_md.initialize_markdown(imgui_bundle.rich_md.MarkdownOptions())
    imgui_bundle.rich_md.get_font_loader_function()()
    yield popups
    imgui_bundle.rich_md.de_initialize_markdown()
    popups.destroy()


def _glyphs() -> list[tuple[float, float]]:
    """Return the top left corner of every glyph drawn in the frame's window."""
    context = imgui.get_current_context()
    assert context is not None
    found: list[tuple[float, float]] = []
    for window in context.windows:
        if "fa#" not in window.name:
            continue
        buffer = window.draw_list.vtx_buffer
        for n in range(buffer.size() - 2):
            start, end = buffer[n], buffer[n + 2]
            width, height = end.pos.x - start.pos.x, end.pos.y - start.pos.y
            textured = start.uv.x != end.uv.x and start.uv.y != end.uv.y
            if 0 < width < 14 and 0 < height < 18 and textured:
                found.append((start.pos.x, (start.pos.y + end.pos.y) / 2))
    return found


def _line_tops(ys: list[float]) -> list[float]:
    """Return the first y of each line of text among ``ys``."""
    ordered = sorted(ys)
    later = [b for a, b in itertools.pairwise(ordered) if b - a > 5]
    return ordered[:1] + later


@pytest.mark.parametrize(
    "first",
    [_PLAIN, "A `terminal` element names " + _PLAIN],
    ids=["plain", "inline-code"],
)
def test_a_wrapped_cell_after_a_wrapped_cell_leaves_no_empty_line(
    display: RealImguiPopups, first: str
) -> None:
    content = f"| Decision | Status |\n|---|---|\n| {first} | {_LONG} |\n"

    display.show_wire("fa", {"kind": "markdown", "id": "md", "content": content})
    display.frames(8)

    glyphs = _glyphs()
    header = min(y for _, y in glyphs if y > min(y for _, y in glyphs) + 20)
    in_header = sorted(x for x, y in glyphs if abs(y - header) <= 5)
    second = next(b for a, b in itertools.pairwise(in_header) if b - a > 30) - 2
    body = _line_tops([y for x, y in glyphs if x >= second and y > header + 5])
    steps = [b - a for a, b in itertools.pairwise(body)]
    assert len(body) >= 2
    assert max(steps) < 1.5 * imgui.get_font_size() + 4
