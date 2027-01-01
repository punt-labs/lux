"""Text a program prints can hold anything, and pointing at it must stay safe.

A click is taken through the renderer, which builds the event the Hub is sent.
"""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.display.renderers.imgui.terminal import ImGuiTerminalRenderer
from punt_lux.display.terminal.presenter import TerminalPresenter
from punt_lux.display.terminal.screen_path import ScreenPath
from punt_lux.display.terminal.view import TerminalView
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.path_interaction import PathClicked


@pytest.fixture
def view() -> Iterator[TerminalView]:
    terminal = TerminalView(100, 6)
    yield terminal
    terminal.close()


def _sent(view: TerminalView, line: str) -> set[str]:
    """Return every path a click anywhere on ``line`` would send."""
    view.feed(line.encode())
    found = (ScreenPath.at(view.term, (col, 0)) for col in range(60))
    return {path.text for path in found if path is not None}


def _click(path: str) -> list[PathClicked]:
    elem = TerminalElement(id="t", session="s")
    heard: list[PathClicked] = []
    elem.add_handler(PathClicked, heard.append)
    factory = MagicMock()
    factory.popups.scene.local = "scene-1"
    factory.popups.scene.hub.wire_token = "hub-1"
    with patch.object(TerminalPresenter, "paint", return_value=path):
        ImGuiTerminalRenderer(elem, factory).paint()
    return heard


@pytest.mark.parametrize(
    ("line", "sent"),
    [
        ("\ue0b0~/project/app.py", {"~/project/app.py"}),  # powerline
        ("\uf07c src/app.py\uf07c", {"src/app.py"}),  # Nerd Font
        ("src/app.py\u200b then", set()),  # zero-width space
        ("src/app.py\u00ad", set()),  # soft hyphen
        ("\U0001f469\u200d\U0001f4bbsrc/app.py", set()),  # joined emoji
        ("docs/a\u200bb.md", set()),
        ("src/my\U0001f469\u200d\U0001f4bbtool.py", set()),
        ("docs/\U0001f469\u200d\U0001f4bb.md", set()),
    ],
)
def test_only_a_private_use_glyph_ends_a_path(
    view: TerminalView, line: str, sent: set[str]
) -> None:
    assert _sent(view, line) == sent


@pytest.mark.parametrize(
    "line",
    [
        "\ue0b0~/project/app.py",
        "src/app.py\u200b",
        "src/a\u00adpp.py",
        "src/\U0001f469\u200d\U0001f4bb.py",
    ],
)
def test_whatever_is_underlined_can_be_clicked(view: TerminalView, line: str) -> None:
    for path in _sent(view, line):
        assert [event.path for event in _click(path)] == [path]


def test_the_renderer_drops_a_path_the_event_refuses() -> None:
    assert _click("a\u200b.py") == []
