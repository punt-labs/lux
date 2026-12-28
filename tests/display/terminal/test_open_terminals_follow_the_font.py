"""Every open terminal takes a new font at once, and no frame moves for it."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

import pytest

from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.wire.model.identity import HubId
from tests.display.real_imgui_popups import RealImguiPopups
from tests.display.terminal.live_font import kept_font

if TYPE_CHECKING:
    from collections.abc import Iterator

    from punt_lux.display.terminal.terminal_text import TerminalText

__all__ = ["kept_font"]

type _Grid = tuple[int, int]
type _Rectangle = tuple[float, float, float, float]

_OPEN = ("build", "notes")


_SHOWN_BY = HubId("hub.example.com", 4242)  # the Hub RealImguiPopups shows from


@final
class _Desk:
    """Two terminals in frames that the Display itself places and sizes."""

    _display: RealImguiPopups
    __slots__ = ("_display",)

    def __new__(cls, display: RealImguiPopups, *, tiled: bool) -> Self:
        self = super().__new__(cls)
        self._display = display
        self.font._size.choose(13.0)  # the default is another one on Linux
        self.font.load()
        if display.layout.is_tiling != tiled:
            display.untile()
        for name in _OPEN:
            display.show_wire(
                name, {"kind": "terminal", "id": name, "session": name}, title=name
            )
            # As if the terminal daemon had answered: only then is a grid painted.
            RemoteSessions.enter_scene(_SHOWN_BY)
            RemoteSessions.get(name)._phase = RemotePhase.READY
        self.paint()
        return self

    @property
    def font(self) -> TerminalText:
        return self._display._server._settings.terminal_font

    def paint(self) -> None:
        """Run frames until any change of size has settled."""
        for _ in range(10):
            self.font.follow()
            self._display.frames()

    def grids(self) -> dict[str, _Grid]:
        """Return the columns and rows each program is told it has."""
        return {name: RemoteSessions.get(name).view.size for name in _OPEN}

    def frames(self) -> dict[str, _Rectangle]:
        """Return where each terminal's frame is, and its size."""
        windows = {name: self._display.frame_window(name) for name in _OPEN}
        return {
            name: (window.pos.x, window.pos.y, window.size.x, window.size.y)
            for name, window in windows.items()
        }


@pytest.fixture(params=[False, True], ids=["floating", "tiled"])
def desk(
    request: pytest.FixtureRequest, monkeypatch: pytest.MonkeyPatch, kept_font: None
) -> Iterator[_Desk]:
    monkeypatch.setattr(RemoteSessions, "_pools", RemoteSessions._pools)
    display = RealImguiPopups(monkeypatch)
    yield _Desk(display, tiled=request.param)
    display.destroy()


def test_a_new_face_and_a_new_size_reach_both_terminals_and_move_neither_frame(
    desk: _Desk,
) -> None:
    grids, frames = desk.grids(), desk.frames()

    desk.font.choose_face("inconsolata")
    desk.paint()
    in_new_face = desk.grids()
    for _step in range(5):
        desk.font.grow()
    desk.paint()
    in_new_size = desk.grids()

    for name in _OPEN:
        assert in_new_face[name][1] > grids[name][1]  # its lines are closer together
        assert in_new_size[name][0] < in_new_face[name][0]
        assert in_new_size[name][1] < in_new_face[name][1]
    assert desk.frames() == frames
