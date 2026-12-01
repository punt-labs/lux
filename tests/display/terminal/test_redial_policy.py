"""Redial timing holds a refused daemon until it changes or the hold passes."""

from __future__ import annotations

import logging
import time
from collections.abc import Iterator
from pathlib import Path
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.display.terminal.hello_refused_error import HelloRefusedError
from punt_lux.display.terminal.redial_policy import (
    RECONNECT_S,
    REFUSAL_RETRY_S,
    RedialPolicy,
)
from punt_lux.display.terminal.remote import STATUS_LIMIT, RemoteSession
from punt_lux.display.terminal.remote_phase import RemotePhase

_REASON = "client speaks A, daemon speaks B"


class _Clock:
    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now


@pytest.fixture
def clock(monkeypatch: pytest.MonkeyPatch) -> _Clock:
    fake = _Clock()
    monkeypatch.setattr(time, "monotonic", fake)
    return fake


@pytest.fixture
def socket_node(tmp_path: Path) -> Path:
    node = tmp_path / "pty.sock"
    node.touch()
    return node


@pytest.fixture
def connection_type() -> Iterator[MagicMock]:
    with patch(
        "punt_lux.display.terminal.redial_policy.TerminalConnection", autospec=True
    ) as patched:
        yield patched


def _live_session(name: str) -> RemoteSession:
    session = RemoteSession(name, "", lambda _frame: None)
    session._phase = RemotePhase.READY  # the state a live attach leaves behind
    return session


class TestDialTiming:
    def test_first_dial_is_immediate(
        self, socket_node: Path, clock: _Clock, connection_type: MagicMock
    ) -> None:
        policy = RedialPolicy(socket_node)
        assert policy.dial() is connection_type.return_value

    def test_other_failure_schedules_a_redial_after_one_second(
        self, socket_node: Path, clock: _Clock, connection_type: MagicMock
    ) -> None:
        policy = RedialPolicy(socket_node)
        policy.failed(OSError("gone"), ())
        clock.now += RECONNECT_S / 2
        assert policy.dial() is None
        clock.now += RECONNECT_S / 2
        assert policy.dial() is connection_type.return_value

    def test_other_failure_returns_the_path_and_error(
        self, socket_node: Path, clock: _Clock
    ) -> None:
        policy = RedialPolicy(socket_node)
        assert policy.failed(OSError("gone"), ()) == f"{socket_node}: gone"


class TestRefusal:
    def test_refusal_fails_live_sessions_and_returns_the_reason(
        self, socket_node: Path, clock: _Clock
    ) -> None:
        policy = RedialPolicy(socket_node)
        session = _live_session("shell")
        shown = policy.failed(HelloRefusedError(_REASON), (session,))
        assert shown == _REASON
        assert session.phase is RemotePhase.FAILED
        assert _REASON in session.status

    def test_refusal_leaves_closed_and_failed_sessions_alone(
        self, socket_node: Path, clock: _Clock
    ) -> None:
        policy = RedialPolicy(socket_node)
        closed = _live_session("closed")
        closed.close()
        failed = _live_session("failed")
        failed.fail("earlier")
        policy.failed(HelloRefusedError(_REASON), (closed, failed))
        assert closed.phase is RemotePhase.CLOSED
        assert failed.status == "failed: earlier"

    def test_refusal_holds_redial_for_thirty_seconds(
        self, socket_node: Path, clock: _Clock, connection_type: MagicMock
    ) -> None:
        policy = RedialPolicy(socket_node)
        policy.failed(HelloRefusedError(_REASON), ())
        for _ in range(29):
            clock.now += 1
            assert policy.dial() is None
        clock.now += 1
        assert policy.dial() is connection_type.return_value
        assert REFUSAL_RETRY_S == 30.0

    def test_unchanged_node_does_not_lift_the_refusal(
        self, socket_node: Path, clock: _Clock, connection_type: MagicMock
    ) -> None:
        policy = RedialPolicy(socket_node)
        policy.failed(HelloRefusedError(_REASON), ())
        clock.now += 1
        assert policy.dial() is None
        connection_type.assert_not_called()

    def test_replaced_node_lifts_the_refusal_and_revives_failed_sessions(
        self, socket_node: Path, clock: _Clock, connection_type: MagicMock
    ) -> None:
        policy = RedialPolicy(socket_node)
        session = _live_session("shell")
        policy.failed(HelloRefusedError(_REASON), (session,))
        assert session.phase is RemotePhase.FAILED

        replacement = socket_node.parent / "replacement"
        replacement.touch()
        replacement.replace(socket_node)
        clock.now += 1

        assert policy.dial() is connection_type.return_value
        assert session.phase is RemotePhase.DISCONNECTED

    def test_lifted_refusal_revives_sessions_after_the_hold(
        self, socket_node: Path, clock: _Clock, connection_type: MagicMock
    ) -> None:
        policy = RedialPolicy(socket_node)
        session = _live_session("shell")
        policy.failed(HelloRefusedError(_REASON), (session,))
        clock.now += REFUSAL_RETRY_S
        assert policy.dial() is connection_type.return_value
        assert session.phase is RemotePhase.DISCONNECTED

    def test_refusal_reason_is_escaped_and_capped_on_the_session(
        self, socket_node: Path, clock: _Clock
    ) -> None:
        policy = RedialPolicy(socket_node)
        session = _live_session("shell")
        policy.failed(HelloRefusedError("x" * (STATUS_LIMIT * 2)), (session,))
        assert session.phase is RemotePhase.FAILED
        assert len(session.status) <= len("failed: ") + STATUS_LIMIT


class TestReporting:
    def test_refusal_is_warned_once_until_connected(
        self, socket_node: Path, clock: _Clock, caplog: pytest.LogCaptureFixture
    ) -> None:
        policy = RedialPolicy(socket_node)
        with caplog.at_level(logging.DEBUG):
            policy.failed(HelloRefusedError(_REASON), ())
            policy.failed(HelloRefusedError(_REASON), ())
            warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
            assert len(warnings) == 1
            policy.connected()
            policy.failed(HelloRefusedError(_REASON), ())
            warnings = [r for r in caplog.records if r.levelno == logging.WARNING]
            assert len(warnings) == 2
