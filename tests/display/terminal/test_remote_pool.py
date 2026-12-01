"""Reply correlation preserves the pool's handshake and channel boundaries."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, PropertyMock, call, patch

import pytest

from punt_lux.display.terminal.hello_refused_error import HelloRefusedError
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.wire.stream.frames import Frame, FrameKind


@pytest.fixture
def pool_and_peers() -> Iterator[tuple[RemotePool, MagicMock, MagicMock]]:
    with (
        patch(
            "punt_lux.display.terminal.remote_pool.AttachmentRequests", autospec=True
        ) as requests_type,
        patch(
            "punt_lux.display.terminal.redial_policy.TerminalConnection", autospec=True
        ) as connection_type,
    ):
        requests = requests_type.return_value
        requests.ready = False
        requests.due.return_value = ()
        connection = connection_type.return_value
        pool = RemotePool(Path("/nonexistent/pty.sock"))
        try:
            yield pool, requests, connection
        finally:
            pool.close()


class TestRemotePoolReplies:
    def test_first_ready_reply_attaches_existing_sessions(
        self, pool_and_peers: tuple[RemotePool, MagicMock, MagicMock]
    ) -> None:
        pool, requests, connection = pool_and_peers
        first = pool.get("first", "sh")
        second = pool.get("second", "sh")

        def ready_reply(data: bytes) -> None:
            requests.ready = True

        requests.receive.side_effect = ready_reply
        connection.pump.return_value = [Frame(0, FrameKind.DATA, b"hello")]
        assert pool.pump()
        requests.receive.assert_called_once_with(b"hello")
        assert requests.attach.call_args_list == [call(2, first), call(3, second)]
        requests.disconnect.assert_not_called()

    @pytest.mark.parametrize("ready", [False, True])
    def test_reply_without_session_does_not_register_a_channel(
        self, pool_and_peers: tuple[RemotePool, MagicMock, MagicMock], ready: bool
    ) -> None:
        pool, requests, connection = pool_and_peers
        session = pool.get("shell", "sh")
        requests.ready = ready
        requests.receive.return_value = None
        connection.pump.return_value = [
            Frame(0, FrameKind.DATA, b"reply"),
            Frame(3, FrameKind.DATA, b"output"),
        ]
        assert not pool.pump()
        requests.receive.assert_called_once_with(b"reply")
        requests.attach.assert_not_called()
        requests.disconnect.assert_called_once_with(
            (session,), "/nonexistent/pty.sock: unexpected terminal channel"
        )

    def test_attach_reply_registers_the_session_channel(
        self, pool_and_peers: tuple[RemotePool, MagicMock, MagicMock]
    ) -> None:
        pool, requests, connection = pool_and_peers
        session = pool.get("shell", "sh")
        requests.ready = True
        requests.receive.return_value = session
        output = Frame(3, FrameKind.DATA, b"output")
        connection.pump.return_value = [Frame(0, FrameKind.DATA, b"attached"), output]
        with (
            patch.object(
                RemoteSession, "channel", new_callable=PropertyMock, return_value=3
            ),
            patch.object(session, "receive") as receive,
        ):
            assert pool.pump()
        requests.receive.assert_called_once_with(b"attached")
        receive.assert_called_once_with(output)
        requests.disconnect.assert_not_called()

    def test_duplicate_channel_disconnects_without_delivering_to_pending_session(
        self, pool_and_peers: tuple[RemotePool, MagicMock, MagicMock]
    ) -> None:
        pool, requests, connection = pool_and_peers
        existing = pool.get("existing", "sh")
        pending = pool.get("pending", "sh")
        requests.ready = True
        requests.receive.side_effect = [existing, pending]
        output = Frame(3, FrameKind.DATA, b"output")
        connection.pump.return_value = [
            Frame(0, FrameKind.DATA, b"attached"),
            output,
            Frame(0, FrameKind.DATA, b"duplicate"),
            output,
        ]
        with (
            patch.object(
                RemoteSession, "channel", new_callable=PropertyMock, return_value=3
            ),
            patch.object(existing, "receive") as existing_receive,
            patch.object(pending, "receive") as pending_receive,
        ):
            assert not pool.pump()
        assert requests.receive.call_args_list == [
            call(b"attached"),
            call(b"duplicate"),
        ]
        existing_receive.assert_called_once_with(output)
        pending_receive.assert_not_called()
        requests.disconnect.assert_called_once_with(
            (existing, pending), "/nonexistent/pty.sock: duplicate terminal channel"
        )

    def test_invalid_reply_disconnects_the_pool(
        self, pool_and_peers: tuple[RemotePool, MagicMock, MagicMock]
    ) -> None:
        pool, requests, connection = pool_and_peers
        session = pool.get("shell", "sh")
        requests.receive.side_effect = ValueError("invalid")
        connection.pump.return_value = [Frame(0, FrameKind.DATA, b"invalid")]
        assert not pool.pump()
        requests.receive.assert_called_once_with(b"invalid")
        requests.disconnect.assert_called_once_with(
            (session,), "/nonexistent/pty.sock: invalid"
        )
        connection.close.assert_called_once_with()


_REASON = "client speaks A, daemon speaks B"


class _Clock:
    """A settable monotonic clock for the pool's retry timing."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clocked_pool(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> Iterator[tuple[RemotePool, MagicMock, MagicMock, _Clock]]:
    clock = _Clock()
    monkeypatch.setattr(time, "monotonic", clock)
    socket_node = tmp_path / "pty.sock"
    socket_node.touch()
    with (
        patch(
            "punt_lux.display.terminal.remote_pool.AttachmentRequests", autospec=True
        ) as requests_type,
        patch(
            "punt_lux.display.terminal.redial_policy.TerminalConnection", autospec=True
        ) as connection_type,
    ):
        requests = requests_type.return_value
        requests.ready = False
        requests.due.return_value = ()
        connection = connection_type.return_value
        connection.pump.return_value = [Frame(0, FrameKind.DATA, b"reply")]
        pool = RemotePool(socket_node)
        try:
            yield pool, requests, connection, clock
        finally:
            pool.close()


class TestHelloRefusal:
    def test_refusal_fails_the_sessions_with_the_daemons_reason(
        self,
        clocked_pool: tuple[RemotePool, MagicMock, MagicMock, _Clock],
    ) -> None:
        pool, requests, _connection, _clock = clocked_pool
        requests.receive.side_effect = HelloRefusedError(_REASON)
        session = pool.get("shell", "sh")
        pool.pump()
        assert session.phase is RemotePhase.FAILED
        assert _REASON in session.status

    def test_refusal_is_logged_as_a_warning_once(
        self,
        clocked_pool: tuple[RemotePool, MagicMock, MagicMock, _Clock],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        pool, requests, _connection, clock = clocked_pool
        requests.receive.side_effect = HelloRefusedError(_REASON)
        pool.get("shell", "sh")
        with caplog.at_level(logging.DEBUG):
            for _ in range(3):
                pool.pump()
                clock.now += 31
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert _REASON in warnings[0].getMessage()

    def test_refusal_is_not_redialled_every_second(
        self,
        clocked_pool: tuple[RemotePool, MagicMock, MagicMock, _Clock],
    ) -> None:
        pool, requests, _connection, clock = clocked_pool
        requests.receive.side_effect = HelloRefusedError("mismatch")
        pool.get("shell", "sh")
        pool.pump()
        for _ in range(20):
            clock.now += 1
            pool.pump()
        assert requests.hello.call_count == 1

    def test_refusal_is_retried_after_the_backoff(
        self,
        clocked_pool: tuple[RemotePool, MagicMock, MagicMock, _Clock],
    ) -> None:
        pool, requests, _connection, clock = clocked_pool
        requests.receive.side_effect = HelloRefusedError("mismatch")
        pool.get("shell", "sh")
        pool.pump()
        clock.now += 31
        pool.pump()
        assert requests.hello.call_count == 2

    def test_a_replaced_socket_node_is_dialled_at_once_and_revives_sessions(
        self,
        clocked_pool: tuple[RemotePool, MagicMock, MagicMock, _Clock],
        tmp_path: Path,
    ) -> None:
        pool, requests, _connection, clock = clocked_pool
        requests.receive.side_effect = HelloRefusedError("mismatch")
        session = pool.get("shell", "sh")
        pool.pump()
        replacement = tmp_path / "replacement"
        replacement.touch()
        replacement.replace(tmp_path / "pty.sock")
        clock.now += 1
        requests.receive.side_effect = None
        pool.pump()
        assert requests.hello.call_count == 2
        assert session.phase is RemotePhase.DISCONNECTED


class TestDisconnectLogging:
    def test_a_repeated_disconnect_reason_is_a_warning_once(
        self,
        clocked_pool: tuple[RemotePool, MagicMock, MagicMock, _Clock],
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        pool, requests, _connection, clock = clocked_pool
        requests.receive.side_effect = ValueError("snapshot identity/version mismatch")
        pool.get("shell", "sh")
        with caplog.at_level(logging.DEBUG):
            for _ in range(4):
                pool.pump()
                clock.now += 2
        warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
        assert len(warnings) == 1
        assert "snapshot identity/version mismatch" in warnings[0].getMessage()
