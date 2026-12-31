"""A path clicked in a terminal becomes an event for the Hub that painted it."""

from __future__ import annotations

from unittest.mock import MagicMock, patch

from punt_lux.display.renderers.imgui.terminal import ImGuiTerminalRenderer
from punt_lux.display.terminal.presenter import TerminalPresenter
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.path_interaction import PathClicked


def _paint(clicked: str) -> list[PathClicked]:
    elem = TerminalElement(id="t", session="s")
    heard: list[PathClicked] = []
    elem.add_handler(PathClicked, heard.append)
    factory = MagicMock()
    factory.popups.scene.local = "scene-1"
    factory.popups.scene.hub.wire_token = "hub-1"
    with patch.object(TerminalPresenter, "paint", return_value=clicked):
        ImGuiTerminalRenderer(elem, factory).paint()
    return heard


def test_a_clicked_path_is_fired_with_its_scene_and_hub() -> None:
    (event,) = _paint("src/app.py:12")
    assert (event.path, event.scene_id, event.element_id, event.hub_token) == (
        "src/app.py:12",
        "scene-1",
        "t",
        "hub-1",
    )


def test_a_frame_with_no_click_fires_nothing() -> None:
    assert _paint("") == []
