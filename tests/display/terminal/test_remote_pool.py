"""Reply correlation preserves the pool's handshake and channel boundaries."""

from __future__ import annotations

from collections.abc import Iterator
from unittest.mock import MagicMock, PropertyMock, call, patch

import pytest

from punt_lux.display.connection.link_arrivals import (
    TerminalDown,
    TerminalFrames,
    TerminalUp,
)
from punt_lux.display.connection.link_requests import (
    TerminalDropped,
    TerminalEstablished,
    TerminalWanted,
)
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.hello_refused_error import HelloRefusedError
from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_pool import RemotePool
from punt_lux.wire.stream.frames import Frame, FrameKind
from tests.display.connection.connection_harness import HUB, terminal_requests


@pytest.fixture
def pool_and_peers() -> Iterator[tuple[RemotePool, MagicMock, Handoff]]:
    with patch(
        "punt_lux.display.terminal.remote_pool.AttachmentRequests", autospec=True
    ) as requests_type:
        requests = requests_type.return_value
        requests.ready = False
        requests.due.return_value = ()
        handoff = Handoff.detached()
        pool = RemotePool(handoff, HUB)
        pool.wear("dark")
        terminal_requests(handoff)
        try:
            yield pool, requests, handoff
        finally:
            pool.close()


class TestRemotePoolReplies:
    def test_first_ready_reply_attaches_existing_sessions(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, _handoff = pool_and_peers
        first = pool.get("first")
        second = pool.get("second")

        def ready_reply(data: bytes) -> None:
            requests.ready = True

        requests.receive.side_effect = ready_reply
        pool.apply(TerminalFrames(1, (Frame(0, FrameKind.DATA, b"hello"),)))
        requests.receive.assert_called_once_with(b"hello")
        requests.theme.assert_called_once_with(1, "dark")
        assert requests.attach.call_args_list == [call(2, first), call(3, second)]
        requests.disconnect.assert_not_called()

    def test_a_ready_reply_tells_the_connection_thread_the_hello_was_accepted(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, handoff = pool_and_peers
        pool.get("first")

        def ready_reply(data: bytes) -> None:
            requests.ready = True

        requests.receive.side_effect = ready_reply
        pool.apply(TerminalFrames(1, (Frame(0, FrameKind.DATA, b"hello"),)))
        assert TerminalEstablished() in terminal_requests(handoff)

    @pytest.mark.parametrize("ready", [False, True])
    def test_reply_without_session_does_not_register_a_channel(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff], ready: bool
    ) -> None:
        pool, requests, handoff = pool_and_peers
        pool.get("shell")
        requests.ready = ready
        requests.receive.return_value = None
        pool.apply(
            TerminalFrames(
                1,
                (
                    Frame(0, FrameKind.DATA, b"reply"),
                    Frame(3, FrameKind.DATA, b"output"),
                ),
            ),
        )
        requests.receive.assert_called_once_with(b"reply")
        requests.attach.assert_not_called()
        assert TerminalDropped(2, "unexpected terminal channel", False) in (
            terminal_requests(handoff)
        )

    def test_attach_reply_registers_the_session_channel(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, _handoff = pool_and_peers
        session = pool.get("shell")
        requests.ready = True
        requests.receive.return_value = session
        output = Frame(3, FrameKind.DATA, b"output")
        with (
            patch.object(
                RemoteSession, "channel", new_callable=PropertyMock, return_value=3
            ),
            patch.object(session, "receive") as receive,
        ):
            pool.apply(
                TerminalFrames(1, (Frame(0, FrameKind.DATA, b"attached"), output))
            )
        requests.receive.assert_called_once_with(b"attached")
        receive.assert_called_once_with(output)
        requests.disconnect.assert_not_called()

    def test_duplicate_channel_drops_without_delivering_to_pending_session(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, handoff = pool_and_peers
        existing = pool.get("existing")
        pending = pool.get("pending")
        requests.ready = True
        requests.receive.side_effect = [existing, pending]
        output = Frame(3, FrameKind.DATA, b"output")
        with (
            patch.object(
                RemoteSession, "channel", new_callable=PropertyMock, return_value=3
            ),
            patch.object(existing, "receive") as existing_receive,
            patch.object(pending, "receive") as pending_receive,
        ):
            pool.apply(
                TerminalFrames(
                    1,
                    (
                        Frame(0, FrameKind.DATA, b"attached"),
                        output,
                        Frame(0, FrameKind.DATA, b"duplicate"),
                        output,
                    ),
                )
            )
        assert requests.receive.call_args_list == [
            call(b"attached"),
            call(b"duplicate"),
        ]
        existing_receive.assert_called_once_with(output)
        pending_receive.assert_not_called()
        assert TerminalDropped(2, "duplicate terminal channel", False) in (
            terminal_requests(handoff)
        )

    def test_invalid_reply_asks_the_connection_thread_to_redial(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, handoff = pool_and_peers
        pool.get("shell")
        requests.receive.side_effect = ValueError("invalid")
        pool.apply(TerminalFrames(1, (Frame(0, FrameKind.DATA, b"invalid"),)))
        assert TerminalDropped(2, "invalid", False) in terminal_requests(handoff)

    def test_the_link_going_down_disconnects_every_session(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, _handoff = pool_and_peers
        session = pool.get("shell")
        pool.apply(TerminalDown(1, "/run/pty.sock: luxd-pty disconnected"))
        requests.disconnect.assert_called_once_with(
            (session,), "/run/pty.sock: luxd-pty disconnected"
        )

    def test_frames_of_an_abandoned_link_are_ignored(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, _handoff = pool_and_peers
        pool.get("shell")
        pool.apply(TerminalFrames(99, (Frame(0, FrameKind.DATA, b"late"),)))
        requests.receive.assert_not_called()


class TestLinkRequests:
    def test_the_first_replica_asks_for_the_daemon_once(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, _requests, handoff = pool_and_peers
        pool.get("one")
        pool.get("two")
        assert terminal_requests(handoff) == (TerminalWanted(1),)

    def test_a_new_connection_says_hello(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, _handoff = pool_and_peers
        pool.get("one")
        pool.apply(TerminalUp(1))
        requests.hello.assert_called_once_with(1)


_REASON = "client speaks A, daemon speaks B"


@pytest.fixture
def refusing_pool(
    pool_and_peers: tuple[RemotePool, MagicMock, Handoff],
) -> tuple[RemotePool, RemoteSession, Handoff]:
    pool, requests, handoff = pool_and_peers
    session = pool.get("shell")
    requests.receive.side_effect = HelloRefusedError(_REASON)
    pool.apply(TerminalFrames(1, (Frame(0, FrameKind.DATA, b"refusal"),)))
    return pool, session, handoff


class TestHelloRefusal:
    def test_refusal_fails_the_sessions_with_the_daemons_reason(
        self, refusing_pool: tuple[RemotePool, RemoteSession, Handoff]
    ) -> None:
        _pool, session, _handoff = refusing_pool
        assert session.phase is RemotePhase.FAILED
        assert _REASON in session.status

    def test_refusal_asks_for_a_long_backoff_redial(
        self, refusing_pool: tuple[RemotePool, RemoteSession, Handoff]
    ) -> None:
        _pool, _session, handoff = refusing_pool
        assert TerminalDropped(2, _REASON, True) in terminal_requests(handoff)

    def test_the_failure_notice_keeps_the_refused_sessions_failed(
        self, refusing_pool: tuple[RemotePool, RemoteSession, Handoff]
    ) -> None:
        pool, session, _handoff = refusing_pool
        pool.apply(TerminalDown(2, _REASON))
        assert session.phase is RemotePhase.FAILED

    def test_the_next_dial_revives_the_refused_sessions(
        self, refusing_pool: tuple[RemotePool, RemoteSession, Handoff]
    ) -> None:
        pool, session, _handoff = refusing_pool
        pool.apply(TerminalDown(2, _REASON))
        pool.apply(TerminalUp(2))
        assert session.phase is RemotePhase.DISCONNECTED

    def test_a_hostile_refusal_reason_is_escaped_and_capped(
        self, pool_and_peers: tuple[RemotePool, MagicMock, Handoff]
    ) -> None:
        pool, requests, _handoff = pool_and_peers
        session = pool.get("shell")
        requests.receive.side_effect = HelloRefusedError(
            "a\nWARNING forged" + "z" * 5000
        )
        pool.apply(TerminalFrames(1, (Frame(0, FrameKind.DATA, b"refusal"),)))
        assert "\n" not in session.status
        assert len(session.status) < 600
