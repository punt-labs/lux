"""Every daemon refusal names its category, so a relay can tell what executed."""

from __future__ import annotations

import logging
import socket
from typing import Never

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.peer import Peer
from punt_lux.pty.process_port import ProcessPort
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.pty.viewers import ViewerBindings
from punt_lux.wire.stream.attach import AttachRequest
from punt_lux.wire.stream.control import ControlCodec, KillRequest
from punt_lux.wire.stream.frames import Frame, FrameDecoder, FrameKind
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import FailureReply, ReplyCodec
from tests.pty.fake_process import FakeFactory
from tests.pty.stream_fakes import Controls


def failure_of(
    core: SessionCore,
    request: AttachRequest | HelloRequest | KillRequest | NewRequest,
) -> FailureReply:
    """Send ``request`` through the control path and return the one failure."""
    client, owned = socket.socketpair()
    client.settimeout(1)
    peer = Peer(owned)
    peer.mark_ready()
    frame = Frame(0, FrameKind.DATA, ControlCodec.encode(request))
    Controls.input(core, ViewerBindings()).receive(peer, frame)
    peer.flush()
    frames = FrameDecoder().feed(client.recv(65536))
    client.close()
    peer.close()
    reply = ReplyCodec.decode(frames[-1].payload)
    assert isinstance(reply, FailureReply)
    assert reply.request_id == request.request_id
    return reply


def test_killing_an_unknown_session_is_not_found() -> None:
    reply = failure_of(SessionCore(FakeFactory()), KillRequest(3, "t0.99"))
    assert (reply.code, reply.retryable) == ("not_found", False)


def test_attaching_an_unknown_session_is_not_found() -> None:
    reply = failure_of(SessionCore(FakeFactory()), AttachRequest(4, "t0.99"))
    assert (reply.code, reply.retryable) == ("not_found", False)


def test_a_label_already_held_is_rejected() -> None:
    core = SessionCore(FakeFactory())
    core.create(NewRequest(1, "build"))
    reply = failure_of(core, NewRequest(2, "build"))
    assert (reply.code, reply.retryable) == ("rejected", False)


def test_the_session_limit_is_rejected_and_retryable() -> None:
    core = SessionCore(FakeFactory(), limit=1)
    core.create(NewRequest(1, "one"))
    reply = failure_of(core, NewRequest(2, "two"))
    assert (reply.code, reply.retryable) == ("rejected", True)


def test_an_unknown_launcher_is_not_found() -> None:
    reply = failure_of(
        SessionCore(FakeFactory()), NewRequest(2, launcher="no-such-launcher")
    )
    assert (reply.code, reply.retryable) == ("not_found", False)


def test_a_hello_for_other_versions_is_rejected() -> None:
    reply = failure_of(SessionCore(FakeFactory()), HelloRequest(1, 1, "other"))
    assert (reply.code, reply.retryable) == ("rejected", False)


def test_a_failed_fork_is_a_fault_that_may_have_executed() -> None:
    def refuse(_spec: SessionSpec) -> ProcessPort:
        raise OSError("fork failed")

    reply = failure_of(SessionCore(refuse), NewRequest(2, "x"))
    assert (reply.code, reply.retryable) == ("fault", True)


def test_a_kill_whose_cleanup_fails_after_it_took_effect_is_a_fault() -> None:
    factory = FakeFactory()
    core = SessionCore(factory)
    session = core.create(NewRequest(1, "doomed"))
    factory.created[0].refuse_close = True
    reply = failure_of(core, KillRequest(5, session.name))
    assert (reply.code, reply.retryable) == ("fault", True)


def test_a_value_error_raised_while_launching_is_a_fault_not_a_bad_request() -> None:
    def refuse(_spec: SessionSpec) -> ProcessPort:
        raise ValueError("setup failed after the fork")

    reply = failure_of(SessionCore(refuse), NewRequest(2, "x"))
    assert (reply.code, reply.retryable) == ("fault", True)


def _session_setup_fails_after_the_fork(
    monkeypatch: pytest.MonkeyPatch, factory: FakeFactory, *, refuse_cleanup: bool
) -> None:
    def fail(*_args: object) -> Never:
        factory.created[-1].refuse_close = refuse_cleanup
        raise OSError("session setup failed")

    monkeypatch.setattr("punt_lux.pty.session_birth.TerminalSession", fail)


@pytest.mark.parametrize("refuse_cleanup", [False, True])
def test_a_failure_after_the_fork_is_a_fault_whose_retry_is_refused_anyway(
    monkeypatch: pytest.MonkeyPatch, refuse_cleanup: bool
) -> None:
    factory = FakeFactory()
    _session_setup_fails_after_the_fork(
        monkeypatch, factory, refuse_cleanup=refuse_cleanup
    )
    reply = failure_of(SessionCore(factory), NewRequest(2, "x", token="a"))
    assert (reply.code, reply.retryable) == ("fault", False)


def test_an_unexpected_error_reaches_the_caller_as_a_fixed_message_and_the_log_keeps_it(
    caplog: pytest.LogCaptureFixture,
) -> None:
    def refuse(_spec: SessionSpec) -> ProcessPort:
        raise OSError("fork failed in /Users/someone/private/dir")

    with caplog.at_level(logging.ERROR, logger="punt_lux.pty.operation_failure"):
        reply = failure_of(SessionCore(refuse), NewRequest(2, "x"))
    assert "/Users/someone" not in reply.error
    assert reply.error
    assert "/Users/someone/private/dir" in caplog.text


def test_a_refused_launcher_holds_no_retry_token() -> None:
    core = SessionCore(FakeFactory())
    failure_of(core, NewRequest(2, launcher="no-such-launcher", token="a"))
    assert core.create(NewRequest(3, "x", token="a")).label == "x"
