"""TerminalLink -- one Hub's terminal stream, served on the connection thread."""

from __future__ import annotations

import selectors
import ssl
from collections.abc import Callable
from typing import TYPE_CHECKING, Literal, Self, assert_never, final

from punt_lux.display.connection.link_arrivals import (
    TerminalDeparted,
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
from punt_lux.kernel.tls_residue import TLS_CALL
from punt_lux.terminal.connection import TerminalConnection

if TYPE_CHECKING:
    import socket

    from punt_lux.display.connection.link_arrivals import TerminalArrival
    from punt_lux.display.connection.link_requests import TerminalRequest
    from punt_lux.wire.stream.frames import Frame

__all__ = ["TerminalLink"]

_READ_BUDGET_S = 0.006
_DRAIN_ON_RELEASE_S = 0.05
_FAILURES = (OSError, EOFError, ValueError, RuntimeError, BufferError)


@final
class TerminalLink:
    """Uses the connections one Hub opens for its terminals.

    Runs on the connection thread alone. The Hub dials, so this holds its latest
    connection as a spare until a terminal wants it. The render thread says when
    a terminal element needs the link (``wanted``, ``released``) and what to
    send; this posts what happened as ``TerminalUp``, ``TerminalFrames`` and
    ``TerminalDown``, each tagged with the link id of the request it answers, so
    the render thread can tell a late arrival from a link it has since given up.
    The wire protocol above the frames (hello, attach, channels) is the render
    thread's: a frame is read here and never interpreted.
    """

    _post: Callable[[TerminalArrival], None]
    _host: str
    _redial: RedialPolicy
    _spare: socket.socket | None
    _connection: TerminalConnection | None
    _link_id: int
    _demand: Literal["closed", "idle", "replicas"]
    _is_absence_told: bool
    _is_departure_told: bool  # since the last offer or change of demand
    __slots__ = (
        "_connection",
        "_demand",
        "_host",
        "_is_absence_told",
        "_is_departure_told",
        "_link_id",
        "_post",
        "_redial",
        "_spare",
    )

    def __new__(cls, host: str, post: Callable[[TerminalArrival], None]) -> Self:
        self = super().__new__(cls)
        self._host, self._post = host, post
        self._redial = RedialPolicy()
        self._spare = self._connection = None
        self._link_id = 0
        self._demand = "closed"
        self._is_absence_told = self._is_departure_told = False
        return self

    @property
    def is_connected(self) -> bool:
        """Whether a terminal stream is in use."""
        return self._connection is not None

    @property
    def holds_stream(self) -> bool:
        """Whether the Hub has a connection here, in use or spare."""
        return self._connection is not None or self._spare is not None

    @property
    def is_closed(self) -> bool:
        """Whether no terminal wants the link."""
        return self._demand == "closed"

    def tell_departure(self) -> None:
        """Say once, until asked anew, that the Hub has gone."""
        if not self._is_departure_told:
            self._is_departure_told = True
            self._post(TerminalDeparted())

    def offer(self, sock: socket.socket) -> None:
        """Hold ``sock``, the Hub's newest connection.

        A Hub opens one only when it holds no other, so a stream still in use is
        dead and is given up.
        """
        if self._connection is not None:
            self._fail("opened a new terminal connection", is_refusal=False)
        self._discard_spare()
        sock.settimeout(0.0)
        self._spare = sock
        self._is_departure_told = False

    def watch(self, sel: selectors.BaseSelector) -> None:
        """Register the stream in use, or the spare so its closing is noticed."""
        if self._connection is not None:
            self._connection.watch(sel)
        elif self._spare is not None:
            sel.register(self._spare, selectors.EVENT_READ, self._spare)

    def seconds_until_service(self) -> float:
        """Return the longest the loop may sleep before this needs a pass."""
        if self._connection is not None:
            return 0.0 if self._connection.has_buffered else float("inf")
        if self._demand == "closed" or (self._spare is None and not self._owes_absence):
            return float("inf")
        return self._redial.seconds_until_due()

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
        """Start answering as ``link_id``; the next pass takes a spare connection.

        The first terminal to wait on the Hub ends any backoff.
        """
        if has_replicas and self._demand != "replicas":
            self._redial.hurry()
            self._is_absence_told = False
        self._link_id = link_id
        self._demand = "replicas" if has_replicas else "idle"
        self._is_departure_told = False

    def released(self) -> None:
        """Send what the user already typed, then close the stream."""
        self._demand = "closed"
        self._is_departure_told = False
        if self._connection is not None:
            self._connection.drain(_DRAIN_ON_RELEASE_S)
            self._close()

    def send(self, frame: Frame) -> None:
        """Queue ``frame`` for the daemon; dropped when no stream is in use."""
        if self._connection is None:
            return
        try:
            self._connection.queue(frame)
        except _FAILURES as error:
            self._fail(str(error), is_refusal=False)

    def dropped(self, link_id: int, reason: str, *, is_refusal: bool) -> None:
        """Close the stream the render thread found unusable; next is ``link_id``."""
        self._link_id = link_id
        if self._connection is not None:
            self._fail(reason, is_refusal=is_refusal)

    def established(self) -> None:
        """Forget earlier failures: the daemon accepted the hello."""
        self._redial.connected()

    def serve(self) -> None:
        """Take a spare when wanted and due, then flush and read the stream."""
        self._check_spare()
        if self._demand == "closed":
            return
        try:
            connection = self._connection or self._adopt_spare()
            if connection is not None and (frames := connection.pump(_READ_BUDGET_S)):
                self._post(TerminalFrames(self._link_id, tuple(frames)))
        except EOFError:
            reason = "closed the stream (it or its terminal daemon stopped)"
            self._fail(reason, is_refusal=False)
        except _FAILURES as error:
            self._fail(str(error), is_refusal=False)

    def close(self) -> None:
        """Close every connection for good."""
        self._demand = "closed"
        self._discard_spare()
        self._close()

    def _adopt_spare(self) -> TerminalConnection | None:
        if self._redial.seconds_until_due() > 0:
            return None
        if self._spare is None:
            self._tell_absence()
            return None
        self._connection = TerminalConnection.adopt(self._spare)
        self._spare = None
        self._is_absence_told = False
        self._post(TerminalUp(self._link_id))
        return self._connection

    @property
    def _owes_absence(self) -> bool:
        return self._demand == "replicas" and not self._is_absence_told

    def _tell_absence(self) -> None:
        """Say once that a waiting terminal's Hub has no connection here."""
        if self._owes_absence:
            self._is_absence_told = True
            message = f"no terminal connection from the Hub on {self._host}"
            self._post(TerminalDown(self._link_id, message))

    def _check_spare(self) -> None:
        """Drop a spare its Hub closed; a Hub says nothing before it is spoken to."""
        if self._spare is None:
            return
        try:
            with TLS_CALL:
                self._spare.recv(1)
        except (BlockingIOError, ssl.SSLWantReadError):
            return
        except OSError as error:
            self._redial.spare_lost(
                f"the Hub on {self._host}: unused connection failed: {error}"
            )
        self._discard_spare()

    def _fail(self, reason: str, *, is_refusal: bool) -> None:
        self._close()
        message = reason if is_refusal else f"the Hub on {self._host}: {reason}"
        is_idle = self._demand != "replicas"
        self._redial.failed(message, is_refusal=is_refusal, is_idle=is_idle)
        self._post(TerminalDown(self._link_id, message))

    def _discard_spare(self) -> None:
        if self._spare is not None:
            self._spare.close()
        self._spare = None

    def _close(self) -> None:
        if self._connection is not None:
            self._connection.close()
        self._connection = None
