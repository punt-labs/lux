"""FittedGroup -- a stretched table inside does not count as wide content."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.fitted_group import FittedGroup

if TYPE_CHECKING:
    from collections.abc import Iterator

_WIDTH = 600.0


@pytest.fixture(autouse=True)
def context() -> Iterator[None]:
    created = imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename("")
    io.display_size = imgui.ImVec2(1000, 700)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    yield
    imgui.destroy_context(created)


def _paint() -> tuple[float, float]:
    """Paint a short table stretched across a wide window; return its measures.

    They are the width the window counts as content, and the group's own.
    """
    group, content, width = FittedGroup(), 0.0, 0.0
    for _ in range(3):
        imgui.get_io().delta_time = 1 / 60
        imgui.new_frame()
        imgui.set_next_window_size((_WIDTH, 300.0))
        imgui.begin("window")
        group.open()
        if imgui.begin_table("t", 1, imgui.TableFlags_.scroll_y.value, (0.0, 90.0)):
            imgui.table_next_column()
            imgui.text("short")
            imgui.end_table()
        group.close()
        width = imgui.get_item_rect_max().x - imgui.get_item_rect_min().x
        content = imgui.internal.get_current_window().content_size.x
        imgui.end()
        imgui.render()
    return content, width


def test_the_window_counts_what_the_table_needs_and_the_group_spans_it_all() -> None:
    content, group = _paint()

    assert content < 100.0
    assert group > _WIDTH - 40.0


def test_a_wider_item_before_the_group_still_counts() -> None:
    imgui.get_io().delta_time = 1 / 60
    imgui.new_frame()
    imgui.begin("window")
    imgui.dummy((400.0, 10.0))
    reach = imgui.internal.get_current_window().dc.cursor_max_pos.x
    group = FittedGroup()

    group.open()
    imgui.text("short")
    group.close()

    assert imgui.internal.get_current_window().dc.cursor_max_pos.x == reach
    imgui.end()
    imgui.render()
