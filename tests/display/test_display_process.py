"""DisplayProcess: starts the connection thread at process start, then paints."""

from __future__ import annotations

import socket
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from punt_lux.display import display_process
from punt_lux.display.connection.socket_binder import SocketBinder
from punt_lux.display.display_process import DisplayProcess
from punt_lux.display.process_lifecycle import ProcessLifecycle
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model import ReadyMessage, recv_message
from punt_lux.wire.model.messages.wire_vocabulary import DISPLAY_VOCABULARY

if TYPE_CHECKING:
    from punt_lux.display.handoff import Handoff
    from punt_lux.display.window_lifecycle import WindowLifecycle


class _StandInLoop:
    """A render loop that does not open a window: it records, and talks to a dial."""

    instances: list[_StandInLoop]

    def __init__(
        self,
        socket_path: str,
        *,
        test_auto_click: bool,
        handoff: Handoff,
        lifecycle: WindowLifecycle,
    ) -> None:
        self.socket_path = socket_path
        self.test_auto_click = test_auto_click
        self.handoff = handoff
        self.lifecycle = lifecycle
        self.greeting: object = None
        _StandInLoop.instances.append(self)

    def run(self) -> None:
        # The window has not opened and the wake is closed, yet a dial is answered.
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as dial:
            dial.connect(self.socket_path)
            self.greeting = recv_message(dial, DISPLAY_VOCABULARY, timeout=3.0)
        self.lifecycle.first_frame()  # as the first paint does
        self.lifecycle.window_closing()


@pytest.fixture
def stand_in(monkeypatch: pytest.MonkeyPatch) -> type[_StandInLoop]:
    _StandInLoop.instances = []
    monkeypatch.setattr(display_process, "RenderLoop", _StandInLoop)
    return _StandInLoop


def _socket_path() -> str:
    return str(Path(tempfile.mkdtemp(prefix="lux-")) / "d.sock")


def test_a_dial_is_greeted_before_the_window_exists(
    stand_in: type[_StandInLoop],
) -> None:
    DisplayProcess(_socket_path()).run()

    (loop,) = stand_in.instances
    assert isinstance(loop.greeting, ReadyMessage)


def test_the_loop_is_given_the_handoff_and_a_process_lifecycle(
    stand_in: type[_StandInLoop],
) -> None:
    DisplayProcess(_socket_path(), test_auto_click=True).run()

    (loop,) = stand_in.instances
    assert loop.test_auto_click is True
    assert isinstance(loop.lifecycle, ProcessLifecycle)


def test_closing_the_window_removes_the_pid_file_and_the_socket(
    stand_in: type[_StandInLoop],
) -> None:
    path = _socket_path()

    DisplayProcess(path).run()

    paths = DisplayPaths(Path(path))
    assert not Path(path).exists()
    assert not paths.pid_path.exists()


def test_a_live_display_already_on_the_path_makes_this_one_return_at_once(
    stand_in: type[_StandInLoop],
) -> None:
    path = _socket_path()
    owner = SocketBinder(DisplayPaths(Path(path))).bind()
    try:
        DisplayProcess(path).run()

        assert stand_in.instances == []
    finally:
        if owner is not None:
            owner.close()
