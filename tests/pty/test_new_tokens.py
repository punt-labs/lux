"""A `new` carrying a token never launches twice while the daemon remembers it.

One test per partition of ``docs/specs/new_tokens_coverage.md``, with the memory scaled
from 256 entries to 2 so that three launches reach the bound.
"""

from __future__ import annotations

import contextlib
import logging
from typing import TYPE_CHECKING, Never, Self

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.new_tokens import NewTokens
from punt_lux.pty.operation_failure import OperationFailure
from punt_lux.pty.process_port import ProcessPort
from punt_lux.pty.session_refusal import (
    SessionError,
    SessionNotFoundError,
    SessionRejectedError,
)
from punt_lux.pty.session_roster import SessionRoster
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.pty.spawn_failure import ProcessLeftBehindError
from punt_lux.pty.theme_book import ThemeBook
from punt_lux.pty.viewers import ViewerBindings
from punt_lux.wire.stream.new_request import NewRequest
from tests.pty.fake_process import FakeFactory, FakeProcess

if TYPE_CHECKING:
    from pytest import LogCaptureFixture, MonkeyPatch

CAP = 2


class Daemon:
    """A core and roster over fake processes, with a memory of ``CAP`` tokens."""

    _factory: FakeFactory
    _core: SessionCore
    _roster: SessionRoster

    def __new__(cls, factory: FakeFactory | None = None) -> Self:
        self = super().__new__(cls)
        self._factory = FlakyFactory() if factory is None else factory
        self._core = SessionCore(self._factory, limit=16, token_cap=CAP)
        self._roster = SessionRoster(
            self._core, ViewerBindings(), ThemeBook(self._core, ViewerBindings())
        )
        return self

    @property
    def factory(self) -> FakeFactory:
        return self._factory

    @property
    def core(self) -> SessionCore:
        return self._core

    @property
    def roster(self) -> SessionRoster:
        return self._roster

    def fail_next_fork(self) -> None:
        """Make the next fork fail; only a ``FlakyFactory`` can."""
        assert isinstance(self._factory, FlakyFactory)
        self._factory.fail_next_fork()

    def new(self, token: str, label: str = "", launcher: str = "") -> str:
        """Ask for a terminal under ``token`` and return the session id."""
        request = NewRequest(1, label, launcher, token=token)
        return str(self._roster.launch(request)["session"])

    @property
    def launches(self) -> int:
        return len(self._factory.created)


class FlakyFactory(FakeFactory):
    """A factory whose next fork can be made to fail."""

    _fail_next: bool

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._fail_next = False
        return self

    def fail_next_fork(self) -> None:
        self._fail_next = True

    def __call__(self, spec: SessionSpec) -> ProcessPort:
        if self._fail_next:
            self._fail_next = False
            raise OSError("fork failed")
        return super().__call__(spec)


def break_session_setup(monkeypatch: MonkeyPatch) -> None:
    """Make the session's construction fail after the process has forked."""

    def fail(*_args: object) -> Never:
        raise OSError("session setup failed")

    monkeypatch.setattr("punt_lux.pty.session_birth.TerminalSession", fail)


def test_nt1_a_first_new_launches_and_the_entry_holds_the_session() -> None:
    daemon = Daemon()
    first = daemon.new("a")
    assert daemon.launches == 1
    assert daemon.core.holds(first)


def test_nt2_a_repeat_while_the_session_runs_returns_it() -> None:
    daemon = Daemon()
    first = daemon.new("a")
    assert daemon.new("a") == first
    assert daemon.launches == 1


def test_nt3_a_repeat_after_the_session_exited_returns_the_original() -> None:
    daemon = Daemon()
    first = daemon.new("a", label="build")
    daemon.roster.kill(first)
    assert not daemon.core.holds(first)
    assert daemon.new("a", label="build") == first
    assert daemon.launches == 1


def test_nt4_a_repeat_whose_session_was_never_recorded_is_rejected(
    monkeypatch: MonkeyPatch,
) -> None:
    daemon = Daemon()
    break_session_setup(monkeypatch)
    with pytest.raises(ProcessLeftBehindError, match="never recorded"):
        daemon.new("a")
    with pytest.raises(
        SessionRejectedError, match=r"token 'a' already started process 123"
    ):
        daemon.new("a")
    assert daemon.launches == 1


def test_nt5a_a_failed_fork_leaves_the_oldest_entry_held() -> None:
    daemon = Daemon()
    oldest = daemon.new("a")
    daemon.new("b")
    daemon.fail_next_fork()
    with pytest.raises(OSError, match="fork failed"):
        daemon.new("c")
    assert daemon.new("a") == oldest
    assert daemon.launches == 2


def test_nt5b_after_a_failed_fork_the_retry_launches_normally() -> None:
    daemon = Daemon()
    oldest = daemon.new("a")
    daemon.new("b")
    daemon.fail_next_fork()
    with pytest.raises(OSError, match="fork failed"):
        daemon.new("c")
    retried = daemon.new("c")
    assert daemon.launches == 3
    assert daemon.new("c") == retried
    daemon.roster.kill(oldest)  # its shell is gone, so only the memory spoke for it
    assert daemon.new("a") != oldest  # the retry's admission evicted the oldest


def test_nt6_a_label_or_launcher_refusal_adds_no_entry() -> None:
    daemon = Daemon()
    daemon.new("a", label="build")
    with pytest.raises(SessionRejectedError):
        daemon.new("b", label="build")
    with pytest.raises(SessionNotFoundError):
        daemon.new("c", launcher="no-such-launcher")
    assert daemon.new("b", label="other")
    assert daemon.new("c")
    assert daemon.launches == 3


def test_nt7_refused_and_repeated_requests_do_not_age_entries() -> None:
    daemon = Daemon()
    oldest = daemon.new("a", label="one")
    daemon.new("b", label="two")
    with pytest.raises(SessionRejectedError):
        daemon.new("c", label="one")
    assert daemon.new("b", label="two")
    assert daemon.new("a", label="one") == oldest
    assert daemon.launches == 2


def test_nt8_the_launch_past_the_bound_drops_exactly_the_oldest() -> None:
    daemon = Daemon()
    first = daemon.new("a")
    second = daemon.new("b")
    daemon.new("c")
    daemon.roster.kill(first)  # a shell that still runs keeps answering its token
    assert daemon.new("b") == second
    assert daemon.new("a") != first
    assert daemon.launches == 4


def test_nt9_a_setup_failure_after_the_fork_keeps_the_entry_and_refuses_the_retry(
    monkeypatch: MonkeyPatch,
) -> None:
    daemon = Daemon()
    break_session_setup(monkeypatch)
    with pytest.raises(ProcessLeftBehindError, match="never recorded"):
        daemon.new("a")
    for _ in range(2):
        with pytest.raises(SessionRejectedError, match="never recorded"):
            daemon.new("a")
    assert daemon.launches == 1


def test_nt10_a_restart_clears_the_memory() -> None:
    before = Daemon()
    first = before.new("a")
    after = Daemon()
    assert after.new("a")
    assert after.launches == 1
    assert before.new("a") == first


def test_nt11_a_survivor_of_shutdown_is_logged_with_its_token(
    caplog: LogCaptureFixture,
) -> None:
    daemon = Daemon()
    daemon.new("a")
    daemon.factory.created[0].refuse_close = True
    with (
        caplog.at_level(logging.ERROR, logger="punt_lux.pty.launch_record"),
        pytest.raises(ExceptionGroup),
    ):
        daemon.core.close()
    logged = " ".join(record.getMessage() for record in caplog.records)
    assert "pid 123" in logged
    assert "token a" in logged


def test_nt12_survival_is_per_process_not_per_token() -> None:
    daemon = Daemon()
    first = daemon.new("a")
    daemon.factory.created[0].refuse_close = True
    with pytest.raises(ExceptionGroup):
        daemon.core.close()
    fresh = Daemon()
    second = fresh.new("a")  # a restarted daemon remembers nothing of "a"
    assert fresh.launches == 1
    assert fresh.core.holds(second)
    assert not fresh.core.holds(first)


def test_a_failed_start_whose_process_survives_is_logged_with_its_token(
    caplog: LogCaptureFixture,
) -> None:
    daemon = Daemon(LeftBehindFactory())
    with pytest.raises(ProcessLeftBehindError):
        daemon.new("a")
    with (
        caplog.at_level(logging.ERROR, logger="punt_lux.pty.launch_record"),
        contextlib.suppress(ExceptionGroup),
    ):
        daemon.core.close()
    logged = " ".join(r.getMessage() for r in caplog.records)
    assert "pid 4242" in logged
    assert "token a)" in logged


def test_admitting_a_token_that_already_started_a_launch_is_refused() -> None:
    daemon = Daemon()
    daemon.core.create(NewRequest(1, "x", token="a"))
    with pytest.raises(SessionRejectedError, match="already started"):
        daemon.core.create(NewRequest(2, "y", token="a"))
    assert daemon.launches == 1


def test_a_request_without_a_token_is_never_remembered() -> None:
    daemon = Daemon()
    assert daemon.new("") != daemon.new("")
    assert daemon.launches == 2


class LeftBehindFactory(FlakyFactory):
    """A factory whose fork succeeded and whose own cleanup then failed."""

    def __call__(self, spec: SessionSpec) -> ProcessPort:
        raise ProcessLeftBehindError(
            4242, "cleanup timed out", FakeProcess(pid=4242, refuse_close=True)
        )


def test_a_setup_failure_whose_cleanup_also_failed_keeps_the_token_held() -> None:
    daemon = Daemon(LeftBehindFactory())
    with pytest.raises(ProcessLeftBehindError):
        daemon.new("a")
    with pytest.raises(SessionRejectedError, match="process 4242"):
        daemon.new("a")


def test_a_repeat_while_the_session_runs_returns_its_live_description() -> None:
    daemon = Daemon()
    first = daemon.roster.launch(NewRequest(1, "build", token="a"))
    again = daemon.roster.launch(NewRequest(1, "build", token="a"))
    assert again == first
    assert {"pid", "state", "ended", "position", "exit_code"} <= set(again)


def test_a_survivor_keeps_its_token_after_the_memory_dropped_it(
    caplog: LogCaptureFixture,
) -> None:
    daemon = Daemon()
    daemon.new("a")
    daemon.factory.created[0].refuse_close = True
    for token in ("b", "c"):  # CAP is 2, so "a" is evicted from the memory
        daemon.new(token)
    with (
        caplog.at_level(logging.ERROR, logger="punt_lux.pty.launch_record"),
        pytest.raises(ExceptionGroup),
    ):
        daemon.core.close()
    assert "token a)" in " ".join(r.getMessage() for r in caplog.records)


@pytest.mark.parametrize("cap", [0, -1])
def test_the_memory_itself_refuses_a_bound_below_one(cap: int) -> None:
    with pytest.raises(ValueError, match="at least one entry"):
        NewTokens(cap)


@pytest.mark.parametrize("cap", [0, -1])
def test_a_memory_that_holds_no_entry_is_refused(cap: int) -> None:
    with pytest.raises(ValueError, match="at least one entry"):
        SessionCore(FakeFactory(), token_cap=cap)


def test_a_held_session_keeps_answering_its_token_after_the_memory_dropped_it() -> None:
    daemon = Daemon()
    first = daemon.new("a")
    daemon.new("b")
    daemon.new("c")  # CAP is 2, so "a" leaves the memory while its shell runs
    assert daemon.launches == 3
    assert daemon.new("a") == first
    assert daemon.launches == 3


def test_a_token_repeated_for_a_different_request_is_rejected() -> None:
    daemon = Daemon()
    daemon.new("a", label="build")
    with pytest.raises(SessionRejectedError, match="different request"):
        daemon.new("a", label="other")
    with pytest.raises(SessionRejectedError, match="different request"):
        daemon.roster.launch(NewRequest(1, "build", token="a", cols=100))
    assert daemon.launches == 1


def test_a_dropped_token_repeated_for_a_different_request_is_rejected() -> None:
    daemon = Daemon()
    daemon.new("a", label="build")
    daemon.new("b")
    daemon.new("c")
    with pytest.raises(SessionRejectedError, match="different request"):
        daemon.new("a", label="other")
    assert daemon.launches == 3


def test_a_token_whose_shell_is_still_being_ended_never_starts_a_second_one() -> None:
    daemon = Daemon()
    first = daemon.new("a")
    daemon.factory.created[0].reaped = False  # the shell outlives its kill
    daemon.roster.kill(first)
    assert not daemon.core.holds(first)
    daemon.new("b")
    daemon.new("c")  # CAP is 2, so "a" leaves the memory while its shell is held
    with pytest.raises(SessionError, match="still being ended"):
        daemon.new("a")
    assert daemon.launches == 3


class LeftBehindOnceFactory(FlakyFactory):
    """A factory whose first fork succeeds and whose cleanup then fails."""

    _stuck: bool

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._stuck = False
        return self

    def __call__(self, spec: SessionSpec) -> ProcessPort:
        if not self._stuck:
            self._stuck = True
            raise ProcessLeftBehindError(
                4242, "cleanup timed out", FakeProcess(pid=4242, refuse_close=True)
            )
        return super().__call__(spec)


def retry_answer(daemon: Daemon, token: str) -> tuple[str, bool]:
    """The reply code and retry flag a daemon gives a retry of ``token``."""
    with pytest.raises((SessionRejectedError, SessionError)) as refusal:
        daemon.new(token)
    return OperationFailure.categorize(refusal.value)


def kill_with_a_reap_that_raises(daemon: Daemon, session: str) -> None:
    """Kill ``session`` whose process then fails to be reaped."""
    daemon.factory.created[0].reaped = False
    daemon.roster.kill(session)
    daemon.factory.created[0].refuse_close = True
    daemon.core.pump()  # the retirement records the failed reap


def test_t8_a_left_behind_token_retried_before_eviction_is_final() -> None:
    """T8: a token whose process never became a session is rejected, not retryable."""
    daemon = Daemon(LeftBehindOnceFactory())
    with pytest.raises(ProcessLeftBehindError):
        daemon.new("a")
    assert retry_answer(daemon, "a") == ("rejected", False)


def test_t8_a_left_behind_token_retried_after_eviction_is_still_final() -> None:
    """T8: eviction from the memory does not turn the final answer retryable."""
    daemon = Daemon(LeftBehindOnceFactory())
    with pytest.raises(ProcessLeftBehindError):
        daemon.new("a")
    daemon.new("b")
    daemon.new("c")  # CAP is 2, so "a" leaves the memory
    assert retry_answer(daemon, "a") == ("rejected", False)
    assert daemon.launches == 2


def test_t9_a_killed_session_whose_reap_raised_is_final_after_eviction() -> None:
    """T9: a failed reap makes the token's answer final once the memory dropped it."""
    daemon = Daemon()
    first = daemon.new("a")
    kill_with_a_reap_that_raises(daemon, first)
    daemon.new("b")
    daemon.new("c")
    assert retry_answer(daemon, "a") == ("rejected", False)
    assert daemon.launches == 3


def test_t10_a_killed_session_awaiting_a_normal_reap_is_retryable() -> None:
    """T10: only a normal end awaiting its reap answers rejected and retryable."""
    daemon = Daemon()
    first = daemon.new("a")
    daemon.factory.created[0].reaped = False
    daemon.roster.kill(first)
    daemon.new("b")
    daemon.new("c")
    assert retry_answer(daemon, "a") == ("rejected", True)


def test_t11_a_failed_reap_is_final_while_the_memory_still_holds_the_token() -> None:
    """T11: the final answer applies the moment the cleanup error is recorded."""
    daemon = Daemon()
    first = daemon.new("a")
    kill_with_a_reap_that_raises(daemon, first)
    assert retry_answer(daemon, "a") == ("rejected", False)
    assert daemon.launches == 1


def test_a_failed_start_still_forgets_the_record_of_a_retired_shell(
    monkeypatch: MonkeyPatch,
) -> None:
    daemon = Daemon()
    first = daemon.new("a", label="build")
    daemon.new("b")
    daemon.roster.kill(first)  # its shell is gone; only a stale record could name it
    with monkeypatch.context() as patched:
        break_session_setup(patched)
        with pytest.raises(ProcessLeftBehindError):
            daemon.new("c")  # CAP is 2, so admitting "c" evicts "a" from the memory
    again = daemon.new("a", label="other")  # a different request is a new one
    assert again != first
