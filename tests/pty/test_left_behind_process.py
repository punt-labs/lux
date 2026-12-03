"""A process the daemon could not end after a failed start stays accounted for."""

from __future__ import annotations

import logging

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.process_port import ProcessPort
from punt_lux.pty.session_refusal import SessionError
from punt_lux.pty.spawn_failure import ProcessLeftBehindError
from punt_lux.wire.stream.new_request import NewRequest
from tests.pty.fake_process import FakeProcess


class LeftBehindFactory:
    """A factory whose fork succeeded and whose own cleanup then failed."""

    process: FakeProcess

    def __init__(self) -> None:
        self.process = FakeProcess(pid=4242)

    def __call__(self, request: NewRequest) -> ProcessPort:
        raise ProcessLeftBehindError(4242, "cleanup timed out", self.process)


def left_behind_core(limit: int = 16) -> tuple[SessionCore, LeftBehindFactory]:
    factory = LeftBehindFactory()
    core = SessionCore(factory, limit=limit)
    with pytest.raises(ProcessLeftBehindError):
        core.create(NewRequest(1, "x"))
    return core, factory


def test_the_message_names_the_process_and_keeps_the_cause_for_the_log() -> None:
    error = ProcessLeftBehindError(4242, "cleanup timed out", FakeProcess(pid=4242))
    assert str(error) == "process 4242 started but its session was never recorded"
    assert error.cause == "cleanup timed out"


def test_the_failure_is_logged_with_the_pid(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR, logger="punt_lux.pty.session_birth"):
        left_behind_core()
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "4242" in logged
    assert "cleanup timed out" in logged


def test_the_process_counts_against_the_session_limit() -> None:
    core, _ = left_behind_core(limit=1)
    with pytest.raises(SessionError, match="limit"):
        core.create(NewRequest(2, "y"))


def test_shutdown_ends_the_process() -> None:
    core, factory = left_behind_core()
    core.close()
    assert factory.process.close_calls == 1
