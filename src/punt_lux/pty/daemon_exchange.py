"""One request and one reply over the local terminal daemon's socket."""

from __future__ import annotations

import os
import select
import socket
import time
from pathlib import Path
from typing import TYPE_CHECKING, Self

from punt_lux.kernel.credentials import PeerCredentials
from punt_lux.pty.peer import Peer
from punt_lux.terminal.hello_versions import HelloVersions
from punt_lux.wire.stream.control import ControlCodec, ControlRequest
from punt_lux.wire.stream.frames import Frame, FrameError, FrameKind
from punt_lux.wire.stream.replies import FailureReply, ReplyCodec, SuccessReply

if TYPE_CHECKING:
    from punt_lux.wire.stream.failure_code import FailureCode

SOCKET_ENVIRONMENT = "LUX_PTY_SOCKET"  # the daemon exports it in PtyServer
# Set in every shell the daemon starts; marks a process as inside a Lux terminal.
TERMINAL_MARKER_ENVIRONMENT = "LUX_IN_TERMINAL"
TIMEOUT_S = 5.0


class SessionRefusedError(RuntimeError):
    """The daemon refused a request, or answered one in a way that cannot be read.

    ``code`` is the daemon's category for the failure. A reply that could not be
    read, and any failure that is not the daemon's own refusal, is a ``fault``:
    the request may have taken effect.
    """

    _code: FailureCode = "fault"

    @classmethod
    def coded(cls, message: str, code: FailureCode) -> Self:
        """Return a refusal that carries the daemon's category ``code``."""
        error = cls(message)
        error._code = code
        return error

    @property
    def code(self) -> FailureCode:
        """The daemon's category for this failure."""
        return self._code


class RetryableRefusalError(SessionRefusedError):
    """The daemon refused, and said the same request may succeed later."""


class DaemonUnreachableError(ConnectionError):
    """No connection was made, so the request was never sent."""


class DaemonStalledError(DaemonUnreachableError):
    """The daemon did not answer the hello in time; the request was never sent."""


class DaemonExchange:
    """Send one request to the daemon at ``path`` and decode its one reply."""

    _path: Path

    def __new__(cls, path: Path) -> Self:
        self = super().__new__(cls)
        self._path = path
        return self

    @property
    def path(self) -> Path:
        return self._path

    @classmethod
    def local(cls) -> Self:
        """Dial the socket the daemon exported to its helpers."""
        return cls(Path(os.environ[SOCKET_ENVIRONMENT]))

    def ask(self, request: ControlRequest) -> SuccessReply:
        """Return the daemon's answer to ``request``; blocks for a bounded time.

        Raises:
            OSError: The daemon is unreachable, hung up or did not answer in time.
            SessionRefusedError: The daemon refused the request or answered nonsense.
        """
        peer = self.dial()
        try:
            return self._converse(peer, request)
        finally:
            peer.close()

    def dial(self) -> Peer:
        """Connect and complete the hello exchange; the caller closes the peer.

        Raises:
            DaemonUnreachableError: No connection could be made or greeted.
            SessionRefusedError: The daemon refused the hello or answered nonsense.
        """
        sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        try:
            sock.settimeout(TIMEOUT_S)
            sock.connect(str(self._path))
            PeerCredentials.require_same_user(sock)
            peer = Peer(sock)
            self._converse(peer, HelloVersions.current().hello(1))
        except TimeoutError as error:
            sock.close()
            raise DaemonStalledError("luxd-pty did not answer the hello") from error
        except OSError as error:
            sock.close()
            raise DaemonUnreachableError(f"luxd-pty unreachable: {error}") from error
        except BaseException:
            sock.close()
            raise
        return peer

    @staticmethod
    def _converse(peer: Peer, request: ControlRequest) -> SuccessReply:
        peer.queue(Frame(0, FrameKind.DATA, ControlCodec.encode(request)))
        deadline = time.monotonic() + TIMEOUT_S
        while time.monotonic() < deadline:
            writing = [peer.socket] if peer.wants_write else []
            select.select([peer.socket], writing, [], 0.1)
            peer.flush()
            try:
                frames = peer.receive()
            except EOFError as error:
                raise ConnectionError("luxd-pty closed the connection") from error
            except FrameError as error:
                raise RetryableRefusalError(
                    "luxd-pty sent an unreadable frame"
                ) from error
            for frame in frames:
                try:
                    reply = ReplyCodec.decode(frame.payload)
                except ValueError as error:
                    raise RetryableRefusalError(
                        "luxd-pty sent an unreadable reply"
                    ) from error
                if isinstance(reply, FailureReply):
                    refusal = (
                        RetryableRefusalError
                        if reply.retryable
                        else SessionRefusedError
                    )
                    raise refusal.coded(reply.error, reply.code)
                return reply
        raise TimeoutError("luxd-pty did not answer")
