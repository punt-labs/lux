"""Unit tests for punt_lux.display.socket_server — SocketListener lifecycle and I/O."""

from __future__ import annotations

import errno
import inspect
import os
import socket
import ssl
import tempfile
import threading
import time
from pathlib import Path
from typing import TYPE_CHECKING, cast

import pytest

from punt_lux.display.client_sender import ClientSender
from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
from punt_lux.display.socket_server import SocketListener
from punt_lux.display.want_write_state import WantWriteState
from punt_lux.service.display_paths import DisplayPaths
from punt_lux.wire.model import (
    PongMessage,
    ReadyMessage,
    RemoteEventHandlerInvocation,
    SceneMessage,
    TextElement,
    recv_message,
    send_message,
)
from punt_lux.wire.model.identity import HubId
from punt_lux.wire.model.messages.wire_vocabulary import (
    DISPLAY_VOCABULARY,
)

if TYPE_CHECKING:
    from punt_lux.wire.model.messages import Message


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _make_tmpdir() -> str:
    """Create a short temp directory for AF_UNIX paths (macOS 104-char limit)."""
    return tempfile.mkdtemp(prefix="lux-")


def _noop_message(_sock: socket.socket, _msg: Message) -> None:
    """No-op message callback."""


def _noop_disconnect(_fd: int) -> None:
    """No-op disconnect callback."""


def _noop_error(_sev: str, _msg: str, _ctx: str) -> None:
    """No-op error callback."""


def _make_server_and_sender() -> tuple[SocketListener, ClientSender]:
    """Create a SocketListener with no-op callbacks, and the sender to its clients."""
    return SocketListener.with_sender(
        SocketListenerCallbacks(
            on_message=_noop_message,
            on_client_disconnected=_noop_disconnect,
            on_error=_noop_error,
        )
    )


def _make_server() -> SocketListener:
    """Create a SocketListener with no-op callbacks."""
    return _make_server_and_sender()[0]


def _connect_client(sock_path: Path) -> socket.socket:
    """Connect a blocking client to the server socket."""
    client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    client.connect(str(sock_path))
    return client


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


class TestSetup:
    """SocketListener.setup creates and binds the listening socket."""

    def test_setup_creates_socket(self) -> None:
        tmpdir = _make_tmpdir()
        sock_path = Path(tmpdir) / "test.sock"
        server = _make_server()
        try:
            server.setup(sock_path)
            assert sock_path.exists()
            assert sock_path.is_socket()
            assert server.server_sock is not None
        finally:
            server.shutdown()

    def test_setup_logs_the_pid_of_a_display_that_ended_without_cleanup(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        # A Display ended by SIGTERM runs none of its own code, so the next start
        # is the process that records that the previous one left its socket behind.
        tmpdir = _make_tmpdir()
        sock_path = Path(tmpdir) / "test.sock"
        dead = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        dead.bind(str(sock_path))
        dead.close()
        DisplayPaths(sock_path).pid_path.write_text("999999999")
        server = _make_server()
        try:
            with caplog.at_level("WARNING"):
                server.setup(sock_path)
        finally:
            server.shutdown()
        assert "previous Display pid=999999999 ended without cleanup" in caplog.text


class TestAcceptAndPoll:
    """SocketListener accepts clients and dispatches messages."""

    def test_accept_and_poll(self) -> None:
        tmpdir = _make_tmpdir()
        sock_path = Path(tmpdir) / "test.sock"
        received: list[tuple[int, Message]] = []

        def on_message(sock: socket.socket, msg: Message) -> None:
            received.append((sock.fileno(), msg))

        server = SocketListener(
            SocketListenerCallbacks(
                on_message=on_message,
                on_client_disconnected=_noop_disconnect,
                on_error=_noop_error,
            )
        )
        try:
            server.setup(sock_path)

            # Connect a client
            client = _connect_client(sock_path)
            try:
                server.accept_connections()

                assert len(server.clients) == 1
                assert server.clients[0].fileno() in server.fd_to_client

                # Client receives ReadyMessage on connect
                ready = recv_message(client, DISPLAY_VOCABULARY, timeout=2.0)
                assert isinstance(ready, ReadyMessage)

                # Send a scene message from client to server
                scene = SceneMessage(
                    id="s1",
                    elements=[TextElement(id="t1", content="hello")],
                    frame_id="s1",
                )
                send_message(client, scene)

                # Poll to read it
                server.poll_clients()
                assert len(received) == 1
                _, msg = received[0]
                assert isinstance(msg, SceneMessage)
                assert msg.id == "s1"
            finally:
                client.close()
        finally:
            server.shutdown()


class TestRemoveClient:
    """SocketListener.remove_client cleans up all per-client state."""

    def test_remove_client_cleanup(self) -> None:
        tmpdir = _make_tmpdir()
        sock_path = Path(tmpdir) / "test.sock"
        disconnected_fds: list[int] = []

        def on_disconnect(fd: int) -> None:
            disconnected_fds.append(fd)

        server = SocketListener(
            SocketListenerCallbacks(
                on_message=_noop_message,
                on_client_disconnected=on_disconnect,
                on_error=_noop_error,
            )
        )
        try:
            server.setup(sock_path)
            client = _connect_client(sock_path)
            try:
                server.accept_connections()
                assert len(server.clients) == 1

                conn = server.clients[0]
                fd = conn.fileno()

                # Register an identity so we can verify cleanup
                server.register_client_identity(
                    fd, kind="test", name="test-client", connect_time=1000.0
                )
                assert fd in server.client_names
                assert fd in server.client_connect_times

                server.remove_client(conn)

                assert len(server.clients) == 0
                assert fd not in server.fd_to_client
                assert fd not in server.client_names
                assert fd not in server.client_connect_times
                assert len(disconnected_fds) == 1
                assert disconnected_fds[0] == fd
            finally:
                client.close()
        finally:
            server.shutdown()

    def test_hub_id_of_still_resolves_during_the_disconnect_callback(self) -> None:
        """A departure reaction reads hub_id_of(fd) from inside the callback.

        RenderLoop._on_client_disconnected retires a departed Hub's menu by
        calling self._socket_listener.hub_id_of(fd) -- so the fd -> HubId
        mapping must survive until on_client_disconnected returns, even
        though every other per-fd fact is already gone by then.
        """
        tmpdir = _make_tmpdir()
        sock_path = Path(tmpdir) / "test.sock"
        hub_id = HubId("pembroke", 123)
        seen_during_callback: list[HubId | None] = []

        def on_disconnect(fd: int) -> None:
            seen_during_callback.append(server.hub_id_of(fd))

        server = SocketListener(
            SocketListenerCallbacks(
                on_message=_noop_message,
                on_client_disconnected=on_disconnect,
                on_error=_noop_error,
            )
        )
        try:
            server.setup(sock_path)
            client = _connect_client(sock_path)
            try:
                server.accept_connections()
                conn = server.clients[0]
                fd = conn.fileno()
                server.register_client_identity(
                    fd, kind="hub", name="hub-a", connect_time=1000.0, hub_id=hub_id
                )

                server.remove_client(conn)

                assert seen_during_callback == [hub_id]  # resolved DURING the callback
                assert server.hub_id_of(fd) is None  # gone once remove_client returns
            finally:
                client.close()
        finally:
            server.shutdown()


class TestRemoveClientDeadFd:
    """remove_client treats a closed socket's fileno()==-1 like an unavailable fd.

    A closed socket returns -1 from ``fileno()`` rather than raising, so keying
    cleanup on it would hit whatever happens to be registered under the -1
    sentinel instead of the real fd.
    """

    def test_negative_fileno_skips_disconnect_callback(self) -> None:
        disconnected_fds: list[int] = []
        server = SocketListener(
            SocketListenerCallbacks(
                on_message=_noop_message,
                on_client_disconnected=disconnected_fds.append,
                on_error=_noop_error,
            )
        )
        dead = _FakeClient(fd=-1)
        sock = _inject_client(server, dead)

        server.remove_client(sock)

        assert sock not in server.clients
        assert disconnected_fds == []

    def test_negative_fileno_does_not_pop_an_unrelated_real_fd(self) -> None:
        server = _make_server()
        server.register_client_identity(
            42, kind="hub", name="lux-mcp", connect_time=1.0, hub_id=_HUB
        )
        dead = _FakeClient(fd=-1)
        sock = _inject_client(server, dead)

        server.remove_client(sock)

        assert server.hub_fd_for(_HUB) == 42
        assert 42 in server.client_names


_HUB = HubId("pembroke", 123)
_HUB_B = HubId("orsett", 456)


class TestHubIdentity:
    """(kind, HubId) tracking and hub_fd_for — the W11 preemption lookup.

    Keyed on ``HubId``, never on the declared name -- ``name`` keeps its
    narrower "what a human calls this" meaning and plays no role here.
    """

    def test_hub_fd_for_finds_the_matching_hub_connection(self) -> None:
        server = _make_server()
        server.register_client_identity(
            10, kind="hub", name="lux-mcp", connect_time=1.0, hub_id=_HUB
        )

        assert server.hub_fd_for(_HUB) == 10

    def test_hub_fd_for_ignores_a_test_connection_of_the_same_hub_id(self) -> None:
        server = _make_server()
        server.register_client_identity(
            10, kind="test", name="lux-mcp", connect_time=1.0, hub_id=_HUB
        )

        assert server.hub_fd_for(_HUB) is None

    def test_hub_fd_for_ignores_a_hub_connection_of_a_different_hub_id(self) -> None:
        server = _make_server()
        server.register_client_identity(
            10, kind="hub", name="lux-mcp", connect_time=1.0, hub_id=_HUB
        )

        assert server.hub_fd_for(_HUB_B) is None

    def test_hub_fd_for_distinguishes_two_hub_ids_sharing_the_same_name(self) -> None:
        """The coexistence fix: every production Hub declares the identical
        hardcoded name, so two distinct Hubs sharing it must both stay found."""
        server = _make_server()
        server.register_client_identity(
            10, kind="hub", name="lux-mcp", connect_time=1.0, hub_id=_HUB
        )
        server.register_client_identity(
            20, kind="hub", name="lux-mcp", connect_time=1.0, hub_id=_HUB_B
        )

        assert server.hub_fd_for(_HUB) == 10
        assert server.hub_fd_for(_HUB_B) == 20

    def test_hub_fd_for_returns_none_when_no_one_is_connected(self) -> None:
        server = _make_server()

        assert server.hub_fd_for(_HUB) is None

    def test_kind_of_returns_the_declared_kind(self) -> None:
        server = _make_server()
        server.register_client_identity(10, kind="test", name="probe", connect_time=1.0)

        assert server.kind_of(10) == "test"

    def test_kind_of_returns_none_before_identifying(self) -> None:
        server = _make_server()

        assert server.kind_of(10) is None

    def test_remove_client_clears_the_kind_too(self) -> None:
        tmpdir = _make_tmpdir()
        sock_path = Path(tmpdir) / "test.sock"
        server = _make_server()
        try:
            server.setup(sock_path)
            client = _connect_client(sock_path)
            try:
                server.accept_connections()
                conn = server.clients[0]
                fd = conn.fileno()
                server.register_client_identity(
                    fd, kind="hub", name="lux-mcp", connect_time=1.0, hub_id=_HUB
                )
                assert server.hub_fd_for(_HUB) == fd

                server.remove_client(conn)

                assert server.hub_fd_for(_HUB) is None
            finally:
                client.close()
        finally:
            server.shutdown()


def _event() -> RemoteEventHandlerInvocation:
    return RemoteEventHandlerInvocation(
        element_id="b", action="click", scene_id="s1", ts=1.0
    )


class TestSendToClient:
    """SocketListener.send_to_client delivers interactions over the wire."""

    def test_send_to_client(self) -> None:
        tmpdir = _make_tmpdir()
        sock_path = Path(tmpdir) / "test.sock"
        server, sender = _make_server_and_sender()
        try:
            server.setup(sock_path)
            client = _connect_client(sock_path)
            try:
                server.accept_connections()

                # Drain the ReadyMessage that accept sends automatically
                ready = recv_message(client, DISPLAY_VOCABULARY, timeout=2.0)
                assert isinstance(ready, ReadyMessage)

                # Now send an interaction
                conn = server.clients[0]
                event = _event()
                sender.send_to_client(conn, event)

                msg = recv_message(client, DISPLAY_VOCABULARY, timeout=2.0)
                assert msg == event
            finally:
                client.close()
        finally:
            server.shutdown()

    def test_remove_idempotent(self) -> None:
        """Calling remove_client twice does not raise."""
        tmpdir = _make_tmpdir()
        sock_path = Path(tmpdir) / "test.sock"
        server = _make_server()
        try:
            server.setup(sock_path)
            client = _connect_client(sock_path)
            try:
                server.accept_connections()
                conn = server.clients[0]
                server.remove_client(conn)
                # Second call is a no-op
                server.remove_client(conn)
                assert len(server.clients) == 0
            finally:
                client.close()
        finally:
            server.shutdown()


class _FakeClient:
    """An injected client socket that EAGAINs, drains, or dies on ``send``.

    Registered directly into the server's client maps so ``send_to_client`` runs
    against it without a real peer. ``fileno`` is a stable positive int so the
    fd-keyed maps behave; ``close`` is recorded so removal can be asserted.
    """

    _eagain_left: int
    _fail_with: OSError | None
    _fd: int
    sent: bytearray
    closed: bool

    def __new__(
        cls, *, fd: int, eagain_before: int = 0, fail_with: OSError | None = None
    ) -> _FakeClient:
        self = super().__new__(cls)
        self._eagain_left = eagain_before
        self._fail_with = fail_with
        self._fd = fd
        self.sent = bytearray()
        self.closed = False
        return self

    def send(self, data: memoryview) -> int:
        if self._fail_with is not None:
            raise self._fail_with
        if self._eagain_left > 0:
            self._eagain_left -= 1
            raise BlockingIOError(errno.EAGAIN, "resource temporarily unavailable")
        self.sent.extend(bytes(data))
        return len(data)

    def fileno(self) -> int:
        return self._fd

    def close(self) -> None:
        self.closed = True


def _inject_client(server: SocketListener, client: _FakeClient) -> socket.socket:
    """Register ``client`` as if just accepted; return it typed as a socket.

    The returned socket-typed handle is what socket-typed APIs and membership
    checks use, so the structural fake never trips the type checker.
    """
    sock = cast("socket.socket", client)
    server.clients.append(sock)
    server.fd_to_client[client.fileno()] = sock
    return sock


def _always_writable(
    _r: list[object], w: list[object], _x: list[object], _t: float
) -> tuple[list[object], list[object], list[object]]:
    """A ``select`` that always reports the write set ready — drain never blocks."""
    return ([], list(w), [])


def _never_writable(
    _r: list[object], _w: list[object], _x: list[object], _t: float
) -> tuple[list[object], list[object], list[object]]:
    """A ``select`` that never reports writability — force the bounded give-up."""
    return ([], [], [])


class TestSendClientLifecycle:
    """send_to_client keeps a slow-but-alive peer; only a dead peer is removed."""

    def test_would_block_then_drains_keeps_client(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A few EAGAINs then a drain delivers the message and keeps the client."""
        monkeypatch.setattr(
            "punt_lux.kernel.bounded_send.select.select", _always_writable
        )
        server, sender = _make_server_and_sender()
        client = _FakeClient(fd=4321, eagain_before=3)
        sock = _inject_client(server, client)

        delivered = sender.send_to_client(sock, _event())

        assert delivered is True
        assert client.sent  # the message bytes landed after the would-blocks
        assert not client.closed
        assert sock in server.clients  # a transient EAGAIN never removes

    def test_dead_peer_removed_immediately(self) -> None:
        """A BrokenPipeError removes the client at once and reports failure."""
        server, sender = _make_server_and_sender()
        client = _FakeClient(fd=4322, fail_with=BrokenPipeError(errno.EPIPE, "gone"))
        sock = _inject_client(server, client)

        delivered = sender.send_to_client(sock, _event())

        assert delivered is False
        assert client.closed
        assert sock not in server.clients

    def test_bounded_give_up_defers_and_keeps_client(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A peer unwritable past the deadline defers (not delivered) but is kept.

        A slow-but-alive peer must not be removed on a would-block -- removing it
        is the original defect. The send reports non-delivery so the caller can
        re-hold, and the connection survives for the next frame or a keepalive.
        """
        monkeypatch.setattr(
            "punt_lux.kernel.bounded_send.select.select", _never_writable
        )
        server, sender = _make_server_and_sender()
        client = _FakeClient(fd=4323, eagain_before=1_000_000)
        sock = _inject_client(server, client)

        delivered = sender.send_to_client(sock, _event())

        assert delivered is False  # unsent this frame
        assert not client.closed  # ...but the alive peer is kept
        assert sock in server.clients

    def test_torn_stream_severs_the_client(self) -> None:
        """A torn stream (a partial frame that can't finish) removes the client.

        Unlike a clean would-block (defer + keep), a half-written frame makes the
        connection unusable -- reusing it would interleave the next frame -- so it
        is severed like a dead peer and never reused.
        """
        from punt_lux.kernel.bounded_send import TornStreamError

        server, sender = _make_server_and_sender()
        client = _FakeClient(fd=4324, fail_with=TornStreamError("stream torn"))
        sock = _inject_client(server, client)

        delivered = sender.send_to_client(sock, _event())

        assert delivered is False
        assert client.closed  # the torn stream is severed
        assert sock not in server.clients


class TestFrameDeadline:
    """A frame-scoped deadline caps every in-frame send's wait past the budget."""

    def test_frame_deadline_supersedes_one_off_budget(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A frame deadline in the past defers at once, not after the 1s one-off wait.

        Before the fix, a burst of Acks / Pongs / query responses under Hub
        backpressure could each spend up to ``_ONE_OFF_SEND_BUDGET`` (1 s) waiting
        on ``select`` — stacking into a multi-second wedge that tripped the ping
        timeout and the macOS "not responding" spinner. With a frame deadline set
        by the render loop, every in-frame send shares that one budget: an
        exhausted budget defers the send at once instead of blocking.
        """
        wait_calls: list[tuple[float, float]] = []

        def _record_wait(
            _r: list[object], _w: list[object], _x: list[object], t: float
        ) -> tuple[list[object], list[object], list[object]]:
            wait_calls.append((time.monotonic(), t))
            return ([], [], [])  # never writable

        monkeypatch.setattr("punt_lux.kernel.bounded_send.select.select", _record_wait)
        server, sender = _make_server_and_sender()
        client = _FakeClient(fd=5001, eagain_before=1_000_000)
        sock = _inject_client(server, client)

        sender.set_frame_deadline(time.monotonic() - 1.0)  # already past
        start = time.monotonic()
        delivered = sender.send_to_client(sock, _event())
        elapsed = time.monotonic() - start

        assert delivered is False  # deferred, not delivered
        assert elapsed < 0.05, f"expected instant defer, took {elapsed:.3f}s"
        # An expired frame deadline means BoundedSend never even tries to wait:
        # remaining <= 0 short-circuits before ``select``.
        assert wait_calls == []
        assert sock in server.clients  # alive-but-slow is never removed

    def test_clear_frame_deadline_restores_one_off_budget(self) -> None:
        """After ``clear_frame_deadline`` a deadline-less send takes the 1s one-off."""
        server, sender = _make_server_and_sender()
        sender.set_frame_deadline(time.monotonic() - 1.0)
        sender.clear_frame_deadline()
        client = _FakeClient(fd=5002)
        sock = _inject_client(server, client)

        # No wait needed: the fake accepts on the first send. Just prove the send
        # succeeds — proving the deadline reset by absence of the immediate defer.
        assert sender.send_to_client(sock, _event()) is True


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


class TestSetupArbitration:
    """setup() self-arbitrates: exactly one binder wins, live owners survive."""

    def test_returns_true_on_cold_bind(self) -> None:
        """A cold path binds and serves, reporting True."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        server = _make_server()
        try:
            assert server.setup(sock_path) is True
            assert server.server_sock is not None
            assert sock_path.is_socket()
        finally:
            server.shutdown()

    def test_returns_false_and_preserves_live_owner(self) -> None:
        """A second setup on a live socket reports False and never unlinks it."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        owner = _make_server()
        intruder = _make_server()
        try:
            assert owner.setup(sock_path) is True
            owner_fd = owner.server_sock.fileno() if owner.server_sock else -1

            assert intruder.setup(sock_path) is False
            assert intruder.server_sock is None

            # The live owner's socket is untouched and still answering.
            assert sock_path.is_socket()
            assert owner.server_sock is not None
            assert owner.server_sock.fileno() == owner_fd
            assert DisplayPaths(sock_path).is_running()
        finally:
            intruder.shutdown()
            owner.shutdown()

    def test_rebinds_over_stale_socket(self) -> None:
        """A dead leftover socket is cleaned and rebound — normal cold start."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        # A bound-but-closed socket leaves a stale file with no listener.
        stale = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        stale.bind(str(sock_path))
        stale.close()
        assert sock_path.is_socket()  # file survives close()

        server = _make_server()
        try:
            assert server.setup(sock_path) is True
            assert server.server_sock is not None
        finally:
            server.shutdown()

    def test_returns_false_on_bind_race(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """An EADDRINUSE at bind (concurrent winner) reports False, not an error."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        # A concurrent display bound the path in the window after our probe;
        # simulate by pre-binding and forcing the probe/cleanup to see nothing.
        winner = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        winner.bind(str(sock_path))
        winner.listen(5)
        monkeypatch.setattr(DisplayPaths, "is_running", _always_dead)
        monkeypatch.setattr(DisplayPaths, "cleanup_stale", _skip_cleanup)

        server = _make_server()
        try:
            assert server.setup(sock_path) is False
            assert server.server_sock is None
            assert sock_path.is_socket()  # the winner's socket is intact
        finally:
            server.shutdown()
            winner.close()

    def test_propagates_non_race_oserror(self, monkeypatch: pytest.MonkeyPatch) -> None:
        """A bind failure that is not a lost race fails loud, not a False return."""
        sock_path = Path(_make_tmpdir()) / "test.sock"
        monkeypatch.setattr(DisplayPaths, "is_running", _always_dead)
        monkeypatch.setattr(DisplayPaths, "cleanup_stale", _skip_cleanup)
        monkeypatch.setattr(socket, "socket", _bind_eacces)

        server = _make_server()
        with pytest.raises(OSError) as exc_info:
            server.setup(sock_path)
        assert exc_info.value.errno == errno.EACCES
        assert server.server_sock is None

    def test_closes_socket_on_post_bind_failure(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        """A listen() failure after a successful bind closes the fd and re-raises.

        A post-bind failure (resource exhaustion) must not leak the bound
        socket. setup wraps bind+listen+setblocking so any OSError closes the
        socket before propagating; a non-race errno still fails loud.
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

        server = _make_server()
        with pytest.raises(OSError) as exc_info:
            server.setup(sock_path)
        assert exc_info.value.errno == errno.ENOMEM  # non-race failure fails loud
        assert server.server_sock is None  # no half-open server retained
        assert created  # the server socket was created
        assert created[-1].fileno() == -1  # ...and closed, not leaked

    def test_concurrent_setup_single_winner(self) -> None:
        """Many threads racing on one path: exactly one binds and serves.

        Repeated across rounds because the bind→listen window is timing
        dependent; a single round can pass by luck. Each round uses a fresh
        path and a tight barrier so all threads enter ``setup`` together.
        """
        for _ in range(4):
            self._assert_single_winner(thread_count=10)

    @staticmethod
    def _assert_single_winner(*, thread_count: int) -> None:
        """Race ``thread_count`` setups on one path; assert exactly one wins.

        The winner mimics the render loop by draining its accept backlog: a
        bound socket that never accepts would fill ``listen()`` and start
        refusing the losers' liveness probes, making a live winner look dead.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        servers = [_make_server() for _ in range(thread_count)]
        results: list[bool] = []
        lock = threading.Lock()
        start = threading.Barrier(thread_count)
        stop = threading.Event()

        def attempt(srv: SocketListener) -> None:
            start.wait()  # release all threads at once to maximize contention
            won = srv.setup(sock_path)
            with lock:
                results.append(won)
            while won and not stop.wait(0.002):
                srv.accept_connections()  # drain the backlog like the render loop

        threads = [threading.Thread(target=attempt, args=(s,)) for s in servers]
        for t in threads:
            t.start()
        try:
            deadline = time.monotonic() + 20.0
            while len(results) < thread_count and time.monotonic() < deadline:
                time.sleep(0.01)
            assert results.count(True) == 1
            assert results.count(False) == thread_count - 1
            assert sum(s.server_sock is not None for s in servers) == 1
            # The one live socket is the winner's — it answers a liveness probe.
            assert DisplayPaths(sock_path).is_running()
        finally:
            stop.set()
            for t in threads:
                t.join(timeout=10.0)
                assert not t.is_alive(), "a racing setup thread never terminated"
            for s in servers:
                s.shutdown()

    def test_stalled_server_not_misread_as_dead(self) -> None:
        """A bound server with many unaccepted connects still probes live.

        Connects queued below the listen backlog do not exhaust it, so a
        liveness probe still connects instead of getting ECONNREFUSED -- a
        briefly-stalled display (not draining accepts) is not misread as dead.
        With the old backlog of 5, this many queued connects would refuse the
        probe and the live server would read as dead.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        server = _make_server()
        pending: list[socket.socket] = []
        try:
            assert server.setup(sock_path) is True
            for _ in range(20):  # a stalled render loop never accepts these
                client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
                client.connect(str(sock_path))
                pending.append(client)
            assert DisplayPaths(sock_path).is_running()  # live, not refused
        finally:
            for client in pending:
                client.close()
            server.shutdown()

    def test_bind_lock_blocks_concurrent_setup(self) -> None:
        """Holding the bind lock stalls a concurrent setup until it is released.

        Directly exercises the bind→listen window: while one caller owns the
        bind lock, a second ``setup`` cannot probe-cleanup-bind, so it cannot
        unlink or bind over the first. It proceeds only once the lock frees.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        dp = DisplayPaths(sock_path)
        server = _make_server()
        result: list[bool] = []
        entered = threading.Event()

        def attempt() -> None:
            entered.set()
            result.append(server.setup(sock_path))

        try:
            with dp.bind_lock():
                worker = threading.Thread(target=attempt)
                worker.start()
                assert entered.wait(timeout=2)
                worker.join(timeout=0.5)
                assert worker.is_alive()  # blocked on the bind lock
                assert server.server_sock is None  # nothing bound yet
            worker.join(timeout=5)
            assert not worker.is_alive(), "concurrent setup hung after lock release"
            assert result == [True]  # bound only after the lock was released
            assert server.server_sock is not None
        finally:
            server.shutdown()

    def test_fresh_bind_survives_concurrent_setup_in_window(self) -> None:
        """A freshly bound (not-yet-listening) socket is never unlinked mid-window.

        The round-2 defect was a concurrent cleanup unlinking a socket another
        process had bound but not yet listened on. A binder holds the bind lock
        and binds without ``listen`` — the exact window. A concurrent ``setup``
        must block on the bind lock, so it can neither unlink the fresh bind nor
        bind over it. The inode is unchanged and the concurrent setup has bound
        nothing until the lock frees; only then does exactly one binder proceed.
        This is the executable counterpart of the model's buggy-variant
        counterexample.
        """
        sock_path = Path(_make_tmpdir()) / "test.sock"
        dp = DisplayPaths(sock_path)
        server = _make_server()
        fresh = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        result: list[bool] = []
        entered = threading.Event()
        worker: threading.Thread | None = None

        def concurrent_setup() -> None:
            entered.set()
            result.append(server.setup(sock_path))

        try:
            with dp.bind_lock():
                fresh.bind(str(sock_path))  # bound, no listen() — the window
                bound_inode = sock_path.stat().st_ino
                worker = threading.Thread(target=concurrent_setup)
                worker.start()
                assert entered.wait(timeout=2)
                worker.join(timeout=0.5)
                assert worker.is_alive()  # blocked on the bind lock
                # Cleanup cannot run: the fresh bind's inode is untouched.
                assert sock_path.stat().st_ino == bound_inode
                assert server.server_sock is None  # concurrent setup bound nothing
            worker.join(timeout=5)
            assert not worker.is_alive(), "concurrent setup hung after lock release"
            assert result == [True]  # exactly one winner, only after the lock freed
            assert server.server_sock is not None
        finally:
            fresh.close()
            server.shutdown()
            if worker is not None:
                worker.join(timeout=5)


class _WantWriteClient:
    """A socket stand-in whose ``recv()`` raises ``SSLWantWriteError`` on demand.

    Mirrors ``_FakeClient``'s injection shape, but for the read side: a
    non-blocking TLS ``recv()`` can want a write before it can finish (a
    normal, rare event) -- the counterpart to ``BoundedSend``'s want-read-
    during-send case (see ``test_bounded_send.py::TestWantReadDuringSend``).
    """

    _want_write_left: int
    _fd: int
    _data: bytes

    def __new__(
        cls, *, fd: int, want_write_before: int = 0, data: bytes = b""
    ) -> _WantWriteClient:
        self = super().__new__(cls)
        self._want_write_left = want_write_before
        self._fd = fd
        self._data = data
        return self

    def recv(self, _bufsize: int) -> bytes:
        if self._want_write_left > 0:
            self._want_write_left -= 1
            raise ssl.SSLWantWriteError
        return self._data

    def fileno(self) -> int:
        return self._fd

    def close(self) -> None:
        """No-op -- ``remove_client`` closes an empty-``recv()`` fd."""


def _inject_want_write_client(
    server: SocketListener, client: _WantWriteClient
) -> socket.socket:
    """Register ``client`` as if just accepted; return it typed as a socket."""
    sock = cast("socket.socket", client)
    server.clients.append(sock)
    server.fd_to_client[client.fileno()] = sock
    return sock


class TestWantWriteDuringRead:
    """``poll_clients`` tracks and selects for a ``recv()``-wants-write fd.

    Before the fix, ``_read_from_client`` deferred a ``SSLWantWriteError``
    to the next poll exactly like a plain want-read -- but the next poll's
    ``select`` only ever watches for readability, never writability, so
    nothing was actually waiting on the condition ``recv()`` needed.
    """

    def test_want_write_is_tracked_and_selected_on_next_poll(self) -> None:
        server = _make_server()
        client = _WantWriteClient(fd=777, want_write_before=1, data=b"")
        sock = _inject_want_write_client(server, client)
        server._registry.register_connection(777, sock)

        server._reader.read(sock)

        assert 777 in server._reader._want_write._fds

        seen_write_watch: list[list[object]] = []

        def fake_select(
            r: list[object], w: list[object], _x: list[object], _t: float
        ) -> tuple[list[object], list[object], list[object]]:
            seen_write_watch.append(list(w))
            return ([], [], [])  # not yet ready -- just prove it was watched

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("punt_lux.display.socket_server.select.select", fake_select)
            server.poll_clients()

        assert seen_write_watch == [[sock]]  # the want-write fd was in the write set

    def test_becoming_writable_retries_and_clears_the_tracked_fd(self) -> None:
        server = _make_server()
        received: list[bytes] = []
        client = _WantWriteClient(fd=778, want_write_before=1, data=b"")
        sock = _inject_want_write_client(server, client)
        server._registry.register_connection(778, sock)

        server._reader.read(sock)
        assert 778 in server._reader._want_write._fds

        def fake_select(
            r: list[object], w: list[object], _x: list[object], _t: float
        ) -> tuple[list[object], list[object], list[object]]:
            return ([], list(w), [])  # the watched fd is now writable

        with pytest.MonkeyPatch.context() as mp:
            mp.setattr("punt_lux.display.socket_server.select.select", fake_select)
            server.poll_clients()

        assert 778 not in server._reader._want_write._fds
        assert received == []  # empty recv() -- the peer closed, client removed
        assert sock not in server.clients


class TestWantWriteCleanup:
    """A tracked want-write fd must not survive its owning connection.

    Left stale, a reused fd would hit ``_WantWriteState.sockets``'s
    ``fd_to_client.__getitem__`` on a fd no longer registered -- a KeyError
    on the very next ``poll_clients`` after reuse.
    """

    def test_remove_client_discards_its_tracked_want_write_fd(self) -> None:
        server = _make_server()
        client = _WantWriteClient(fd=779, want_write_before=1, data=b"")
        sock = _inject_want_write_client(server, client)
        server._registry.register_connection(779, sock)
        server._reader.read(sock)
        assert 779 in server._reader._want_write._fds

        server.remove_client(sock)

        assert 779 not in server._reader._want_write._fds

    def test_shutdown_clears_every_tracked_want_write_fd(self) -> None:
        server = _make_server()
        client = _WantWriteClient(fd=780, want_write_before=1, data=b"")
        sock = _inject_want_write_client(server, client)
        server._registry.register_connection(780, sock)
        server._reader.read(sock)
        assert 780 in server._reader._want_write._fds

        server.shutdown()

        assert server._reader._want_write._fds == set()

    def test_a_reused_fd_after_shutdown_does_not_inherit_stale_want_write(
        self,
    ) -> None:
        """The exact reuse hazard: fd 781 tracked as want-write, shutdown,
        then a fresh connection reuses fd 781 -- poll_clients must not
        KeyError resolving it to a socket that no longer exists."""
        server = _make_server()
        client = _WantWriteClient(fd=781, want_write_before=1, data=b"")
        sock = _inject_want_write_client(server, client)
        server._registry.register_connection(781, sock)
        server._reader.read(sock)
        assert 781 in server._reader._want_write._fds

        server.shutdown()

        reused = _WantWriteClient(fd=781, want_write_before=0, data=b"")
        reused_sock = _inject_want_write_client(server, reused)
        server._registry.register_connection(781, reused_sock)

        server.poll_clients()  # must not raise KeyError on the stale fd


class TestAWriteSelectNeverRaisesOnADepartedClient:
    def test_a_tracked_fd_with_no_socket_left_is_logged_and_forgotten(
        self, caplog: pytest.LogCaptureFixture
    ) -> None:
        state = WantWriteState()
        state.set(5, wants=True)
        state.set(6, wants=True)
        live = cast("socket.socket", object())

        with caplog.at_level("WARNING"):
            assert state.sockets({6: live}) == [live]

        assert "fd 5" in caplog.text
        assert state.sockets({}) == [], "the stale fd was dropped, not kept"
        assert "fd 6" in caplog.text  # and now 6 has no socket either

    def test_a_client_closed_before_it_was_removed_is_still_forgotten_by_its_fd(
        self,
    ) -> None:
        gone: list[int] = []
        server = SocketListener(
            SocketListenerCallbacks(
                on_message=_noop_message,
                on_client_disconnected=gone.append,
                on_error=_noop_error,
            )
        )
        ours, theirs = socket.socketpair()
        fd = ours.fileno()
        server._registry.register_connection(fd, ours)
        server._clients.append(ours)
        server._reader._want_write.set(fd, wants=True)
        ours.close()  # closed early: fileno() now reports -1

        server.remove_client(ours)

        theirs.close()
        assert gone == [fd]
        assert fd not in server._registry.fd_to_client
        assert fd not in server._reader._want_write._fds


class TestAReplyHasOneDoor:
    """A reply leaves only through ``reply_to_client``; no other door lets one out."""

    def test_the_event_door_takes_an_event_and_nothing_else_by_its_type(self) -> None:
        event = inspect.signature(ClientSender.send_to_client).parameters["event"]

        assert event.annotation == RemoteEventHandlerInvocation.__name__

    def test_reply_to_client_sends_a_reply(self) -> None:
        server, sender = _make_server_and_sender()
        client = _FakeClient(fd=7002)
        sock = _inject_client(server, client)

        sender.reply_to_client(sock, PongMessage(ts=1.0))

        assert client.sent

    def test_a_reply_that_missed_its_deadline_severs_the_client(
        self, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        monkeypatch.setattr(
            "punt_lux.kernel.bounded_send.select.select", _never_writable
        )
        server, sender = _make_server_and_sender()
        client = _FakeClient(fd=7003, eagain_before=1_000_000)
        sock = _inject_client(server, client)

        sender.reply_to_client(sock, PongMessage(ts=1.0))

        assert sock not in server.clients
        assert client.closed
