"""Give transport clients a live terminal with a Display placement decision."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager

from punt_lux.hub import hub_display, hub_lifecycle
from punt_lux.kernel.client_host import UNOBSERVED
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.connection_scoped_id import ConnectionScopedId
from punt_lux.wire.model.elements.terminal import TerminalElement
from punt_lux.wire.model.ids import SceneId
from punt_lux.wire.model.room_placement import RoomPlacement
from punt_lux.wire.model.scene_presentation import ScenePresentation
from punt_lux.wire.model.scope import Scope
from punt_lux.wire.model.terminal_origin import TerminalOrigin

ORIGIN = TerminalOrigin("0a1b2c3d.7")
ROOM = "a" * 32
_DAEMON = ClientIdentity.terminal_daemon(30)
_FRAME = ConnectionScopedId.compose(_DAEMON.connection_id, f"terminal-{ORIGIN.session}")


def place(room: str, *, serial: int) -> None:
    """Apply an ordered Display decision to the live showing of the terminal."""
    decision = RoomPlacement(
        layout_id="1" * 32,
        generation=hub_display.frames.generation_of(_FRAME),
        serial=serial,
        room=room,
        minimized=False,
        user_placed=True,
    )
    assert hub_display.rooms.receive(_FRAME, _FRAME, decision)


@contextmanager
def terminal_window(*, lease_ttl: float = 30, title: str = "") -> Generator[None]:
    """Install the daemon's window before clients connect, then retire it."""
    daemon = ClientIdentity.terminal_daemon(lease_ttl)
    owner = daemon.connection_id
    assert owner == _DAEMON.connection_id
    hub_lifecycle.identify(owner, daemon, UNOBSERVED)
    try:
        hub_display.show_scene(
            Scope.in_process(owner),
            SceneId(_FRAME),
            [TerminalElement(id="shell", session=ORIGIN.session)],
            ScenePresentation(_FRAME, "Terminal", frame_title=title),
        )
        yield
    finally:
        hub_display.frames.remove_frame(_FRAME)
        hub_lifecycle.depart(owner)


@contextmanager
def placed_terminal(*, lease_ttl: float = 30) -> Generator[None]:
    """Supply a Display decision only for headless tests."""
    with terminal_window(lease_ttl=lease_ttl):
        place(ROOM, serial=1)
        yield


if __name__ == "__main__":
    from punt_lux.hub.luxd import main

    with placed_terminal():
        main()
