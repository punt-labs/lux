"""One nonblocking, retryable TCP bind for Display mTLS."""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import socket
from ipaddress import ip_address
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.nonblocking import Nonblocking

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["CrossHostAddress"]

logger = logging.getLogger(__name__)

_LISTEN_BACKLOG = 128
_PASSING_BIND_ERRORS = frozenset(
    {errno.EADDRNOTAVAIL, errno.EADDRINUSE, errno.ENETDOWN, errno.ENETUNREACH}
)
_FIRST_BIND_RETRY = 0.5
_BIND_RETRY_LIMIT = 5.0


@final
class CrossHostAddress:
    """The configured address: its listening socket, or the wait for one."""

    _host: str
    _port: int
    _sock: socket.socket | None  # PY-TS-14 OK: None until the bind succeeds
    _waiting_on: str
    _delay: float
    _due: float
    _clock: Callable[[], float]
    __slots__ = (
        "_clock",
        "_delay",
        "_due",
        "_host",
        "_port",
        "_sock",
        "_waiting_on",
    )

    def __new__(cls, host: str, port: int, clock: Callable[[], float]) -> Self:
        self = super().__new__(cls)
        self._host = host
        self._port = port
        self._sock = None
        self._waiting_on = ""
        self._delay = _FIRST_BIND_RETRY
        self._due = 0.0
        self._clock = clock
        return self

    @property
    def endpoint(self) -> tuple[str, int]:
        """Return the requested endpoint, including one still waiting to bind."""
        return self._host, self._port

    @property
    def sock(self) -> socket.socket | None:
        """Return the listening socket, ``None`` while the bind is still awaited."""
        return self._sock

    def bind(self) -> None:
        """Bind and listen, or note why not yet and when to try again.

        Raises:
            OSError: If waiting cannot help, naming the address.
        """
        try:
            self._sock = self._open()
        except OSError as exc:
            reason = os.strerror(exc.errno) if exc.errno else str(exc)
            if exc.errno not in _PASSING_BIND_ERRORS:
                msg = f"cannot listen on {self._host} port {self._port}: {reason}"
                raise OSError(exc.errno, msg) from exc
            self._waiting_on = reason
            self._due = self._clock() + self._delay
            self._delay = min(self._delay * 2, _BIND_RETRY_LIMIT)

    def retry(self) -> None:
        """Try the bind again when it is due, saying so once it listens."""
        if self._sock is not None or self._clock() < self._due:
            return
        previous = self._waiting_on
        try:
            self.bind()
        except OSError as exc:
            # Raising here would stop the connection thread and the local leg with it.
            self._due = self._clock() + _BIND_RETRY_LIMIT
            if str(exc) != previous:
                self._waiting_on = str(exc)
                logger.warning("%s; retrying", exc)
            return
        if self._sock is not None or self._waiting_on != previous:
            self.report()

    def report(self) -> None:
        """Log where Hubs are accepted, or what the listener is waiting for."""
        if self._sock is None:
            logger.warning(
                "cannot listen on %s port %d yet: %s; retrying",
                self._host,
                self._port,
                self._waiting_on,
            )
            return
        host, port = self._sock.getsockname()[:2]
        logger.info("cross-host Display listening on %s port %d", host, port)
        if ip_address(host).is_loopback:
            logger.warning(
                "cross-host address %s is loopback: no other machine can reach this "
                "Display; give --display-tls-host this machine's private network "
                "address",
                host,
            )

    def close(self) -> None:
        """Close the listening socket, if one is open."""
        if self._sock is not None:
            with contextlib.suppress(OSError):
                self._sock.close()
            self._sock = None

    def _open(self) -> socket.socket:
        family = socket.AF_INET6 if ":" in self._host else socket.AF_INET
        sock = socket.socket(family, socket.SOCK_STREAM)
        try:
            sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
            sock.bind((self._host, self._port))
            sock.listen(_LISTEN_BACKLOG)
            Nonblocking.set(sock)
        except OSError:
            sock.close()  # never leak the bound fd on a failed setup
            raise
        return sock
