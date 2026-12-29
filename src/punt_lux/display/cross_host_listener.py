"""CrossHostListener -- the Display's opt-in second listening socket (DES-090 W8).

A ``ssl.SSLSocket`` is a ``socket.socket`` subtype, so once a handshake
completes the connection joins ``SocketListener``'s ordinary client set and
is indistinguishable from an ``AF_UNIX`` one (system.tex
§"Coexistence with the Local Fast Path"). What this module owns is the span
*before* that: accept must never hand a freshly-connected peer to the
ordinary path until its TLS handshake -- including client-certificate
verification -- has fully completed, and that handshake must never block
the render thread, which already drives every other network wait on this
single frame-by-frame cadence. A peer that completes the TCP handshake and
then stalls or trickles its ``ClientHello`` gets exactly one bounded budget
of wall-clock time, never an unbounded block (T1's opportunistic scanner).
"""

from __future__ import annotations

import contextlib
import errno
import logging
import os
import select
import socket
import ssl
import time
from collections.abc import Callable
from ipaddress import ip_address
from typing import Literal, Self, final

from punt_lux.display.nonblocking import Nonblocking
from punt_lux.kernel.first_report import FirstReport
from punt_lux.kernel.tls_residue import TLS_CALL
from punt_lux.trust.tcp_liveness import TcpLiveness

logger = logging.getLogger(__name__)

__all__ = ["CrossHostListener"]

# Generous for a legitimate peer's round trip; tight enough that a stalled or
# slow-rolled peer cannot hold a pending-handshake slot indefinitely.
_HANDSHAKE_BUDGET = 5.0

# Mirrors SocketListener's own AF_UNIX backlog -- a briefly-stalled accept
# loop must not misread a queued-but-not-yet-accepted peer as refused.
_LISTEN_BACKLOG = 128

# Caps the pending-handshake set against a burst that accumulates within one
# _HANDSHAKE_BUDGET window (accept_pending admits at most one peer per frame,
# but a budget of several seconds at a high frame rate still adds up): once
# full, a newly-accepted peer is refused rather than growing the set further.
_MAX_PENDING = 64

# Bind failures that clear by themselves: the address is not on this machine yet
# (no network), or another process holds the port for now.
_PASSING_BIND_ERRORS = frozenset(
    {errno.EADDRNOTAVAIL, errno.EADDRINUSE, errno.ENETDOWN, errno.ENETUNREACH}
)
_FIRST_BIND_RETRY = 0.5
_BIND_RETRY_LIMIT = 5.0

_HandshakeOutcome = Literal["pending", "ready", "failed"]


@final
class _PendingHandshake:
    """One accepted, not-yet-verified TLS socket and its drop deadline."""

    _sock: ssl.SSLSocket
    _peer: str
    _deadline: float
    _failure: str
    __slots__ = ("_deadline", "_failure", "_peer", "_sock")

    def __new__(cls, sock: ssl.SSLSocket, peer: str, deadline: float) -> Self:
        self = super().__new__(cls)
        self._sock = sock
        self._peer = peer
        self._deadline = deadline
        self._failure = ""
        return self

    @property
    def sock(self) -> ssl.SSLSocket:
        """Return the wrapped, not-yet-verified socket."""
        return self._sock

    @property
    def peer(self) -> str:
        """Return the address the peer connected from."""
        return self._peer

    @property
    def failure(self) -> str:
        """Return why the handshake failed; empty unless ``pump`` said so."""
        return self._failure

    def is_expired(self, now: float) -> bool:
        """Return whether ``now`` (monotonic) has passed this entry's deadline."""
        return now >= self._deadline

    def pump(self) -> _HandshakeOutcome:
        """Drive one non-blocking ``do_handshake()`` step.

        ``SSLWantReadError``/``SSLWantWriteError`` are the expected retry
        signals on a non-blocking socket -- report "pending" and the caller
        tries again next frame. Any other ``ssl.SSLError`` (untrusted CA,
        bad cert, protocol failure) or a torn transport is a hard reject,
        closed the same as an expired deadline.
        """
        try:
            with TLS_CALL:  # the connection thread serves every other link
                self._sock.do_handshake()
        except (ssl.SSLWantReadError, ssl.SSLWantWriteError):
            return "pending"
        except (ssl.SSLError, OSError) as exc:
            self._failure = str(exc)
            return "failed"
        return "ready"


@final
class _ListenAddress:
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


@final
class CrossHostListener:
    """The Display's opt-in TLS listening socket: mutual auth, bounded handshake.

    Fail-closed by construction: no listener exists until a caller binds
    one via :meth:`setup`, mirroring ``LoopbackTransportPolicy``'s own "no
    listener exists until asked for" default. Every accepted socket sits in
    a pending-handshake set -- kept separate from ``SocketListener``'s own
    client dicts -- until its handshake completes; only then is it hedged
    over to the caller (:meth:`pump_ready`'s return value) to promote into
    the ordinary reader set. This class never touches that ordinary set
    itself: it has no knowledge of ``_clients``/``_readers``, only of raw
    and pending sockets.
    """

    _address: _ListenAddress | None  # PY-TS-14 OK: None until setup
    _ssl_context: ssl.SSLContext
    _pending: dict[int, _PendingHandshake]
    _handshake_budget: float
    _max_pending: int
    _clock: Callable[[], float]
    _refusals: FirstReport
    __slots__ = (
        "_address",
        "_clock",
        "_handshake_budget",
        "_max_pending",
        "_pending",
        "_refusals",
        "_ssl_context",
    )

    def __new__(
        cls,
        ssl_context: ssl.SSLContext,
        handshake_budget: float = _HANDSHAKE_BUDGET,
        max_pending: int = _MAX_PENDING,
        clock: Callable[[], float] = time.monotonic,
    ) -> Self:
        if ssl_context.verify_mode != ssl.CERT_REQUIRED:
            # Fail-closed at construction: no call site can hand this listener a
            # context that accepts a peer without a client certificate. Mutual
            # auth is the whole cross-host trust argument (system.tex T1); a
            # server context that skips it would let any TCP peer in.
            msg = "cross-host ssl_context must set verify_mode=ssl.CERT_REQUIRED"
            raise ValueError(msg)
        self = super().__new__(cls)
        self._address = None
        self._ssl_context = ssl_context
        self._pending = {}
        self._handshake_budget = handshake_budget
        self._max_pending = max_pending
        self._clock = clock
        self._refusals = FirstReport(logger)
        return self

    @property
    def server_sock(self) -> socket.socket | None:
        """Return the listening socket, or ``None`` while there is none."""
        return None if self._address is None else self._address.sock

    @property
    def pending_count(self) -> int:
        """Return the number of sockets awaiting a completed handshake."""
        return len(self._pending)

    def setup(self, host: str, port: int) -> None:
        """Listen on ``host:port``, a numeric address, now or as soon as it can be.

        An address that is not on this machine yet, or a busy port, is retried
        by ``accept_pending``. A prior listening socket is closed first.

        Raises:
            OSError: If waiting cannot help, such as a port this user may not bind.
        """
        if self._address is not None:
            self._address.close()
        self._address = _ListenAddress(host, port, self._clock)
        self._address.bind()

    def log_bound_address(self) -> None:
        """Log where the listener accepts Hubs, or why it does not yet.

        Separate from :meth:`setup`, which fails before the process has a log to
        write to.

        Raises:
            ValueError: If the listener is not set up.
        """
        if self._address is None:
            raise ValueError("cross-host listener is not set up")
        self._address.report()

    def shutdown(self) -> None:
        """Close the listening socket and every pending (unverified) connection."""
        for pending in self._pending.values():
            with contextlib.suppress(OSError):
                pending.sock.close()
        self._pending.clear()
        if self._address is not None:
            self._address.close()
            self._address = None

    def accept_pending(self) -> None:
        """Accept any newly-connected peers into the pending-handshake set.

        Never blocks: the raw socket is wrapped in the server's
        ``ssl.SSLContext`` non-blocking, with ``do_handshake_on_connect=False``
        so the wrap itself cannot stall -- the handshake is driven
        explicitly, one step per frame, by :meth:`pump_ready`. A peer
        accepted once the pending set is already at :data:`_MAX_PENDING` is
        refused immediately -- admission control against a burst that
        accumulates within one handshake-budget window, since each frame
        admits at most one new peer but a multi-second budget still adds up.
        """
        if self._address is None:
            return
        self._address.retry()
        if (server := self._address.sock) is None:
            return
        readable, _, _ = select.select([server], [], [], 0)
        if not readable:
            return
        try:
            raw, address = server.accept()
        except BlockingIOError:
            return  # the readable-select was stale by the time accept() ran
        except OSError as exc:
            logger.debug("cross-host accept() failed: %s", exc)
            return
        if len(self._pending) >= self._max_pending:
            # One key for every peer: an unauthenticated machine must not
            # be able to fill the log.
            self._refusals.report(
                "pending set full",
                "cross-host pending-handshake set full (%d); refusing new peer",
                self._max_pending,
            )
            with contextlib.suppress(OSError):
                raw.close()
            return
        try:
            Nonblocking.set(raw)
            # A Hub that loses power sends no FIN, so without this its windows
            # stay up and its return looks like a second Hub.
            TcpLiveness().apply(raw)
            tls_sock = self._ssl_context.wrap_socket(
                raw, server_side=True, do_handshake_on_connect=False
            )
        except OSError as exc:
            logger.warning("cross-host peer dropped, socket setup failed: %s", exc)
            with contextlib.suppress(OSError):
                raw.close()
            return
        deadline = self._clock() + self._handshake_budget
        self._pending[tls_sock.fileno()] = _PendingHandshake(
            tls_sock, str(address[0]), deadline
        )

    def pump_ready(self) -> list[ssl.SSLSocket]:
        """Drive every pending handshake one step; return newly-verified sockets.

        A pending connection past its deadline is dropped unconditionally,
        mid-handshake if need be -- the fail-closed backstop against a
        stalled or slow-rolled peer. Each remaining pending socket gets
        exactly one non-blocking ``do_handshake()`` call this frame,
        mirroring the render loop's own per-frame cadence; this method
        never waits.
        """
        now = self._clock()
        ready: list[ssl.SSLSocket] = []
        for fd in list(self._pending):
            pending = self._pending[fd]
            if pending.is_expired(now):
                self._report(pending.peer, "the handshake deadline expired")
                self._drop(fd)
                continue
            outcome = pending.pump()
            if outcome == "pending":
                continue
            del self._pending[fd]
            if outcome == "ready":
                self._refusals.recovered()
                ready.append(pending.sock)
            else:
                self._report(pending.peer, pending.failure)
                with contextlib.suppress(OSError):
                    pending.sock.close()
        return ready

    def _report(self, peer: str, reason: str) -> None:
        """Report a refused peer, without a line for each retry."""
        self._refusals.report(
            (peer, reason), "cross-host handshake with %s failed: %s", peer, reason
        )

    def _drop(self, fd: int) -> None:
        """Remove and close a pending entry by fd; a no-op if already gone."""
        pending = self._pending.pop(fd, None)
        if pending is not None:
            with contextlib.suppress(OSError):
                pending.sock.close()
