"""HeldSelection finds nothing where no frame has the focus.

A highlighted document and code block are covered in
``tests/display/test_typing_after_a_click.py``.
"""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import ImVec2, imgui

from punt_lux.display.keys.held_selection import HeldSelection

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def context() -> Iterator[None]:
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = ImVec2(800, 600)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value
    try:
        yield
    finally:
        imgui.destroy_context()


def test_no_focused_window_holds_no_selection(context: None) -> None:
    imgui.new_frame()
    imgui.internal.focus_window(None)

    assert not HeldSelection(imgui).exists()
    imgui.render()
