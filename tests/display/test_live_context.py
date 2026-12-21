"""LiveContext reads the current ImGui context and refuses to run without one."""

from __future__ import annotations

from typing import TYPE_CHECKING

import pytest
from imgui_bundle import imgui

from punt_lux.display.live_context import LiveContext

if TYPE_CHECKING:
    from collections.abc import Iterator


@pytest.fixture
def context() -> Iterator[None]:
    """Make a context current for one test, outside any frame."""
    created = imgui.create_context()
    try:
        yield
    finally:
        imgui.destroy_context(created)


def test_no_current_context_is_a_programming_error(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(imgui, "get_current_context", lambda: None)
    with pytest.raises(RuntimeError, match="no ImGui context is current"):
        LiveContext()


@pytest.mark.usefixtures("context")
def test_a_fresh_context_has_no_open_popup_and_no_table() -> None:
    live = LiveContext()
    assert (live.open_popup_depth, live.begin_popup_depth, live.is_in_table) == (
        0,
        0,
        False,
    )


@pytest.mark.usefixtures("context")
def test_a_fresh_context_lists_no_popup_ids_and_no_hovered_window() -> None:
    live = LiveContext()
    assert (live.open_popup_ids, live.hovered_window) == ([], None)


@pytest.mark.usefixtures("context")
def test_current_window_outside_a_frame_is_a_programming_error() -> None:
    with pytest.raises(RuntimeError, match="no ImGui window is being built"):
        _ = LiveContext().current_window
