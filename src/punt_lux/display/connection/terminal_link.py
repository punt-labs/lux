"""TerminalLink -- the Display's terminal daemon socket, on the connection thread."""

from __future__ import annotations

import selectors
from typing import TYPE_CHECKING, Self, assert_never, final

from punt_lux.display.connection.link_arrivals import (
    TerminalDown,
    TerminalFrames,
    TerminalUp,
)
from punt_lux.display.connection.link_requests import (
    TerminalDropped,
    TerminalEstablished,
    TerminalReleased,
    TerminalSend,
    TerminalWanted,
)
from punt_lux.display.connection.redial_policy import RedialPolicy
from punt_lux.kernel.home_paths import LuxHome

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

    from punt_lux.display.connection.inbox import Inbox
    from punt_lux.display.connection.link_requests import TerminalRequest
    from punt_lux.terminal.connection import TerminalConnection
    from punt_lux.wire.stream.frames import Frame

__all__ = ["TerminalLink"]

_READ_BUDGET_S = 0.006
_DRAIN_ON_RELEASE_S = 0.05
_POLL_WHILE_DIALLING_S = 0.25
_POLL_WHILE_IDLE_S = 1.0  # how soon a new daemon socket is noticed
_FAILURES = (OSError, EOFError, ValueError, RuntimeError, BufferError)


@final
class TerminalLink:
    """Dials the terminal daemon on demand, reads its frames and writes its input.

    Runs on the connection thread alone. The render thread says when a terminal
    element needs the daemon (``wanted``, ``released``) and what to send; this
    posts what happened as ``TerminalUp``, ``TerminalFrames`` and
    ``TerminalDown``, each tagged with the link id of the request it answers, so
    the render thread can tell a late arrival from a dial it has since given up.
    The wire protocol above the frames (hello, attach, channels) is the render
    thread's: a frame is read here and never interpreted.
    """

    _inbox: Inbox
    _redial: RedialPolicy
    _connection: TerminalConnection | None
    _link_id: int
    _is_wanted: bool
    _has_replicas: bool  # a terminal is waiting on the daemon
    __slots__ = (
        "_connection",
        "_has_replicas",
        "_inbox",
        "_is_wanted",
        "_link_id",
        "_redial",
    )

    def __new__(
        cls,
        inbox: Inbox,
        path_of: Callable[[], Path] = LuxHome.display_pty_socket,
    ) -> Self:
        self = super().__new__(cls)
        self._inbox = inbox
        self._redial = RedialPolicy(path_of)
        self._connection = None
        self._link_id = 0
        self._is_wanted = self._has_replicas = False
        return self

    @property
    def is_connected(self) -> bool:
        """Whether a socket to the daemon is open."""
        return self._connection is not None

    def watch(self, sel: selectors.BaseSelector) -> None:
        """Register the open daemon socket with ``sel``; nothing when none is open."""
        if self._connection is not None:
            self._connection.watch(sel)

    def seconds_until_service(self) -> float:
        """Return the longest the loop may sleep before this needs a pass."""
        if not self._is_wanted or self._connection is not None:
            return float("inf")
        poll = _POLL_WHILE_DIALLING_S if self._has_replicas else _POLL_WHILE_IDLE_S
        return min(self._redial.seconds_until_due(), poll)

    def apply(self, request: TerminalRequest) -> None:
        """Carry out one request the render thread posted."""
        match request:
            case TerminalWanted(link_id=link_id, has_replicas=has_replicas):
                self.wanted(link_id, has_replicas=has_replicas)
            case TerminalReleased():
                self.released()
            case TerminalSend(frame=frame):
                self.send(frame)
            case TerminalDropped(link_id=link_id, reason=reason, is_refusal=refusal):
                self.dropped(link_id, reason, is_refusal=refusal)
            case TerminalEstablished():
                self.established()
            case _:
                assert_never(request)

    def wanted(self, link_id: int, *, has_replicas: bool = True) -> None:
        """Start answering as ``link_id``; the next pass dials if no socket is open.

        The first terminal to wait on the daemon ends any backoff.
        """
        if has_replicas and not self._has_replicas:
            self._redial.hurry()
        self._link_id = link_id
        self._is_wanted, self._has_replicas = True, has_replicas

    def released(self) -> None:
        """Send what the user already typed, then close the socket."""
        self._is_wanted = self._has_replicas = False
        if self._connection is not None:
            self._connection.drain(_DRAIN_ON_RELEASE_S)
            self._close()

    def send(self, frame: Frame) -> None:
        """Queue ``frame`` for the daemon; dropped when no socket is open."""
        if self._connection is None:
            return
        try:
            self._connection.queue(frame)
        except _FAILURES as error:
            self._fail(str(error), is_refusal=False)

    def dropped(self, link_id: int, reason: str, *, is_refusal: bool) -> None:
        """Close the socket the render thread found unusable; redial as ``link_id``."""
        self._link_id = link_id
        if self._connection is not None:
            self._fail(reason, is_refusal=is_refusal)

    def established(self) -> None:
        """Forget earlier failures: the daemon accepted the hello."""
        self._redial.connected()

    def serve(self) -> None:
        """Dial when wanted and due, then flush and read what the daemon sent."""
        if not self._is_wanted:
            return
        try:
            if self._connection is None and not self._dial():
                return
            if self._connection is not None:
                self._read(self._connection)
        except _FAILURES as error:
            self._fail(str(error), is_refusal=False)

    def close(self) -> None:
        """Close the socket for good."""
        self._is_wanted = False
        self._close()

    def _dial(self) -> bool:
        dialled = self._redial.dial()
        if dialled is None:
            return False
        self._connection = dialled
        self._inbox.post(TerminalUp(self._link_id))
        return True

    def _read(self, connection: TerminalConnection) -> None:
        if frames := connection.pump(_READ_BUDGET_S):
            self._inbox.post(TerminalFrames(self._link_id, tuple(frames)))

    def _fail(self, reason: str, *, is_refusal: bool) -> None:
        was_open = self._connection is not None
        self._close()
        message = reason if is_refusal else f"{self._redial.path}: {reason}"
        is_idle = not self._has_replicas
        self._redial.failed(message, is_refusal=is_refusal, is_idle=is_idle)
        # A failed dial nobody is waiting on is no news to the render thread.
        if was_open or self._has_replicas:
            self._inbox.post(TerminalDown(self._link_id, message))

    def _close(self) -> None:
        if self._connection is not None:
            self._connection.close()
        self._connection = None
