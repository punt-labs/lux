"""Shared fixtures for the render tests."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

if TYPE_CHECKING:
    from collections.abc import Callable, Iterator


@pytest.fixture
def frame() -> Iterator[Callable[[Callable[[], None]], None]]:
    """Return a function that runs a callback inside one real ImGui frame."""
    imgui.create_context()
    io = imgui.get_io()
    io.set_ini_filename(None)
    io.display_size = imgui.ImVec2(1000.0, 800.0)
    io.backend_flags |= imgui.BackendFlags_.renderer_has_textures.value

    def run(body: Callable[[], None]) -> None:
        imgui.new_frame()
        imgui.set_next_window_pos(imgui.ImVec2(0.0, 0.0))
        imgui.set_next_window_size(imgui.ImVec2(600.0, 500.0))
        imgui.begin("w")
        try:
            body()
        finally:
            imgui.end()
            imgui.render()

    yield run
    imgui.destroy_context()
