"""SocketBinder: one binder wins the Display's socket path; a live owner survives."""

from __future__ import annotations

import errno
import os
import socket
import tempfile
import threading
import time
from pathlib import Path

import pytest

from punt_lux.display.connection.socket_binder import SocketBinder
from punt_lux.service.display_paths import DisplayPaths


def _make_tmpdir() -> str:
    """Create a short temp directory for AF_UNIX paths (macOS 104-char limit)."""
    return tempfile.mkdtemp(prefix="lux-")


def _bind(path: Path) -> socket.socket | None:
    """Bind ``path`` as a Display would at process start."""
    return SocketBinder(DisplayPaths(path)).bind()


def _close(*socks: socket.socket | None) -> None:
    for sock in socks:
        if sock is not None:
            sock.close()


class _BindRaises:
    """Fake socket whose bind raises a chosen ``OSError`` — for the race window."""

    _errno: int

    def __new__(cls, errno_val: int) -> _BindRaises:
        self = super().__new__(cls)
        self._errno = errno_val
        return self

    def bind(self, _addr: str) -> None:
        raise OSError(self._errno, os.strerror(self._errno))

    def close(self) -> None:
        """No-op close so ``setup`` can release the failed socket."""


def _always_dead(_self: DisplayPaths) -> bool:
    """Force the liveness probe to report DEAD (simulate the race window)."""
    return False


def _skip_cleanup(_self: DisplayPaths) -> None:
    """No-op cleanup so a pre-bound race socket survives to the bind."""


def _bind_eacces(*_args: object, **_kwargs: object) -> _BindRaises:
    """Socket factory whose bind fails with a non-race ``EACCES``."""
    return _BindRaises(errno.EACCES)


class TestBindArbitration:
    """bind() self-arbitrates: exactly one binder wins, live owners survive."""

    def test_returns_a_listener_on_cold_bind(self) -> None:
        """A cold path binds and listens, returning the listening socket."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        listener = _bind(sock_path)
        try:
            assert listener is not None
            assert sock_path.is_socket()
        finally:
            _close(listener)

    def test_the_listener_is_non_blocking(self) -> None:
        """The connection loop selects on it, so accept must never block."""
        listener = _bind(Path(_make_tmpdir()) / "test.sock")
        try:
            assert listener is not None
            assert listener.getblocking() is False
        finally:
            _close(listener)

    def test_returns_none_and_preserves_live_owner(self) -> None:
        """A second bind on a live socket yields None and never unlinks it."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        owner = _bind(sock_path)
        intruder: socket.socket | None = None
        try:
            assert owner is not None
            owner_fd = owner.fileno()

            intruder = _bind(sock_path)

            assert intruder is None
            assert sock_path.is_socket()
            assert owner.fileno() == owner_fd
            assert DisplayPaths(sock_path).is_running()
        finally:
            _close(intruder, owner)

    def test_rebinds_over_stale_socket(self) -> None:
        """A dead leftover socket is cleaned and rebound -- normal cold start."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        # A bound-but-closed socket leaves a stale file with no listener.
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(str(sock_path))
        stale.close()
        assert sock_path.is_socket()  # file survives close()

        listener = _bind(sock_path)
        try:
            assert listener is not None
        finally:
            _close(listener)

    def test_returns_none_on_bind_race(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """An EADDRINUSE at bind (concurrent winner) yields None, not an error."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        # A concurrent display bound the path in the window after our probe;
        # simulate by pre-binding and forcing the probe/cleanup to see nothing.
        winner = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        winner.bind(str(sock_path))
        winner.listen(5)
        monkeypatch.setattr(DisplayPaths, "is_running", _always_dead)
        monkeypatch.setattr(DisplayPaths, "cleanup_stale", _skip_cleanup)

        try:
            assert _bind(sock_path) is None
            assert sock_path.is_socket()  # the winner's socket is intact
        finally:
            winner.close()

    def test_propagates_non_race_oserror(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A bind failure that is not a lost race fails loud, not a None return."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        monkeypatch.setattr(DisplayPaths, "is_running", _always_dead)
        monkeypatch.setattr(DisplayPaths, "cleanup_stale", _skip_cleanup)
        monkeypatch.setattr(socket, "socket", _bind_eacces)

        with pytest.raises(OSError) as exc_info:
            _bind(sock_path)
        assert exc_info.value.errno == errno.EACCES

    def test_closes_socket_on_post_bind_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A listen() failure after a successful bind closes the fd and re-raises.

        A post-bind failure (resource exhaustion) must not leak the bound
        socket: any OSError closes it before propagating, and a non-race errno
        still fails loud.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        created: list[socket.socket] = []
        real_socket = socket.socket

        def tracking_socket(family: int, type_: int) -> socket.socket:
            sock = real_socket(family, type_)
            created.append(sock)
            return sock

        def failing_listen(_self: socket.socket, _backlog: int) -> None:
            raise OSError(errno.ENOMEM, "cannot allocate memory")

        monkeypatch.setattr(socket, "socket", tracking_socket)
        monkeypatch.setattr(real_socket, "listen", failing_listen)

        with pytest.raises(OSError) as exc_info:
            _bind(sock_path)
        assert exc_info.value.errno == errno.ENOMEM  # non-race failure fails loud
        assert created  # the server socket was created
        assert created[-1].fileno() == -1  # ...and closed, not leaked

    def test_concurrent_bind_single_winner(self) -> None:
        """Many threads racing on one path: exactly one binds and listens.

        Repeated across rounds because the bind-to-listen window is timing
        dependent; a single round can pass by luck.
        """
        for _ in range(4):
            self._assert_single_winner(thread_count=10)

    @staticmethod
    def _assert_single_winner(*, thread_count: int) -> None:
        """Race ``thread_count`` binders on one path; assert exactly one wins.

        The winner drains its accept backlog as the connection loop does: a
        bound socket that never accepts would fill ``listen()`` and start
        refusing the losers' liveness probes, making a live winner look dead.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        listeners: list[socket.socket | None] = []
        lock = threading.Lock()
        start = threading.Barrier(thread_count)
        stop = threading.Event()

        def attempt() -> None:
            start.wait()  # release all threads at once to maximize contention
            listener = _bind(sock_path)
            with lock:
                listeners.append(listener)
            while listener is not None and not stop.wait(0.002):
                try:
                    listener.accept()[0].close()  # drain the backlog
                except BlockingIOError:
                    continue

        threads = [threading.Thread(target=attempt) for _ in range(thread_count)]
        for t in threads:
            t.start()
        try:
            deadline = time.monotonic() + 20.0
            while len(listeners) < thread_count and time.monotonic() < deadline:
                time.sleep(0.01)
            assert sum(x is not None for x in listeners) == 1
            assert sum(x is None for x in listeners) == thread_count - 1
            # The one live socket is the winner's -- it answers a liveness probe.
            assert DisplayPaths(sock_path).is_running()
        finally:
            stop.set()
            for t in threads:
                t.join(timeout=10.0)
                assert not t.is_alive(), "a racing bind thread never terminated"
            _close(*listeners)

    def test_stalled_listener_not_misread_as_dead(self) -> None:
        """A bound listener with many unaccepted connects still probes live.

        Connects queued below the listen backlog do not exhaust it, so a
        liveness probe still connects instead of getting ECONNREFUSED -- a
        briefly-stalled display (not draining accepts) is not misread as dead.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        listener = _bind(sock_path)
        pending: list[socket.socket] = []
        try:
            assert listener is not None
            for _ in range(20):  # a stalled display never accepts these
                client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                client.connect(str(sock_path))
                pending.append(client)
            assert DisplayPaths(sock_path).is_running()  # live, not refused
        finally:
            _close(listener, *pending)

    def test_bind_lock_blocks_concurrent_bind(self) -> None:
        """Holding the bind lock stalls a concurrent bind until it is released.

        While one caller owns the bind lock, a second ``bind`` cannot
        probe-cleanup-bind, so it cannot unlink or bind over the first. It
        proceeds only once the lock frees.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        dp = DisplayPaths(sock_path)
        result: list[socket.socket | None] = []
        entered = threading.Event()

        def attempt() -> None:
            entered.set()
            result.append(_bind(sock_path))

        try:
            with dp.bind_lock():
                worker = threading.Thread(target=attempt)
                worker.start()
                assert entered.wait(timeout=2)
                worker.join(timeout=0.5)
                assert worker.is_alive()  # blocked on the bind lock
                assert result == []  # nothing bound yet
            worker.join(timeout=5)
            assert not worker.is_alive(), "concurrent bind hung after lock release"
            assert len(result) == 1
            assert result[0] is not None  # bound only after the lock was released
        finally:
            _close(*result)

    def test_fresh_bind_survives_concurrent_bind_in_window(self) -> None:
        """A freshly bound (not-yet-listening) socket is never unlinked mid-window.

        A binder holds the bind lock and binds without ``listen`` -- the exact
        window. A concurrent ``bind`` must block on the bind lock, so it can
        neither unlink the fresh bind nor bind over it. The inode is unchanged
        and the concurrent bind has bound nothing until the lock frees.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        dp = DisplayPaths(sock_path)
        fresh = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        result: list[socket.socket | None] = []
        entered = threading.Event()
        worker: threading.Thread | None = None

        def concurrent_bind() -> None:
            entered.set()
            result.append(_bind(sock_path))

        try:
            with dp.bind_lock():
                fresh.bind(str(sock_path))  # bound, no listen() -- the window
                bound_inode = sock_path.stat().st_ino
                worker = threading.Thread(target=concurrent_bind)
                worker.start()
                assert entered.wait(timeout=2)
                worker.join(timeout=0.5)
                assert worker.is_alive()  # blocked on the bind lock
                # Cleanup cannot run: the fresh bind's inode is untouched.
                assert sock_path.stat().st_ino == bound_inode
                assert result == []  # the concurrent bind bound nothing
            worker.join(timeout=5)
            assert not worker.is_alive(), "concurrent bind hung after lock release"
            assert len(result) == 1  # one outcome, reached only after the lock freed
        finally:
            fresh.close()
            _close(*result)
            if worker is not None:
                worker.join(timeout=5)
