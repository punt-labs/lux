"""Cancelling a call ends its own subprocess, and no other call's child.

The stand-in ``bd`` is a script that records its start and then sleeps, so the
condition is the one a slow hosted database makes -- a child in flight -- without
a database and without a clock to race.
"""

from __future__ import annotations

import asyncio
import logging
import os
import subprocess
import sys
import threading
from pathlib import Path
from typing import TYPE_CHECKING, Protocol, cast

import pytest

from punt_lux.applets.process_child import ProcessChild, ProcessLeash
from punt_lux.applets.process_exit import ProcessCancelledError, ProcessExit
from punt_lux.beads.bd_command import BdOutput, BdRun, BoardScope

if TYPE_CHECKING:
    from collections.abc import Callable

_SLEEP = [sys.executable, "-c", "import time; time.sleep(60)"]
_QUICK = [sys.executable, "-c", "print('done')"]
_JOIN_SECONDS = 10


def _silent_bd(directory: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    """Put a ``bd`` on PATH that signals it has started, then never answers."""
    started = directory / "started"
    script = directory / "bd"
    script.write_text(f'#!/bin/sh\necho $$ > "{started}"\nexec sleep 60\n')
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{directory}:/usr/bin:/bin")
    return started


def _bd_with_grandchild(
    directory: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path]:
    """A ``bd`` whose child holds its pipes, so ending ``bd`` alone is not enough."""
    started = directory / "started"
    grandchild = directory / "grandchild"
    script = directory / "bd"
    script.write_text(
        f'#!/bin/sh\nsleep 60 &\necho $! > "{grandchild}"\n'
        f'echo $$ > "{started}"\nwait\n'
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{directory}:/usr/bin:/bin")
    return started, grandchild


def _scope() -> BoardScope:
    return BoardScope.for_board(all_issues=False)


def _await(path: Path) -> None:
    """Block until the stand-in ``bd`` has announced it is running."""
    waiting = threading.Event()
    while not path.exists() and not waiting.wait(0.02):
        pass


def _in_thread(work: Callable[[], None]) -> threading.Thread:
    worker = threading.Thread(target=work)
    worker.start()
    return worker


def test_cancel_ends_the_attached_child() -> None:
    leash = ProcessLeash()
    child = ProcessChild(_SLEEP, leash)

    leash.cancel()

    with pytest.raises(ProcessCancelledError):
        child.output(_JOIN_SECONDS)


def test_a_child_started_after_cancel_is_ended_and_reads_as_cancelled() -> None:
    leash = ProcessLeash()
    leash.cancel()

    child = ProcessChild(_SLEEP, leash)

    with pytest.raises(ProcessCancelledError):
        child.output(_JOIN_SECONDS)


def test_a_finished_child_is_left_alone_by_cancel() -> None:
    leash = ProcessLeash()
    child = ProcessChild(_QUICK, leash)
    exit_ = child.output(_JOIN_SECONDS)

    leash.cancel()

    assert exit_.stdout.strip() == "done"


def test_cancel_with_no_child_is_a_no_op() -> None:
    ProcessLeash().cancel()


def test_cancel_ends_every_child_the_call_started() -> None:
    leash = ProcessLeash()
    first = ProcessChild(_SLEEP, leash)
    second = ProcessChild(_SLEEP, leash)

    leash.cancel()

    with pytest.raises(ProcessCancelledError):
        first.output(_JOIN_SECONDS)
    with pytest.raises(ProcessCancelledError):
        second.output(_JOIN_SECONDS)


def test_one_child_finishing_does_not_release_another_the_call_still_runs() -> None:
    leash = ProcessLeash()
    slow = ProcessChild(_SLEEP, leash)
    ProcessChild(_QUICK, leash).output(_JOIN_SECONDS)

    leash.cancel()

    with pytest.raises(ProcessCancelledError):
        slow.output(_JOIN_SECONDS)


def test_a_thread_nobody_bound_a_leash_to_gets_one_nothing_holds() -> None:
    first = ProcessLeash.current()
    second = ProcessLeash.current()

    assert first is not second


def test_an_unheld_leash_is_never_cancelled() -> None:
    assert not ProcessLeash.current().cancelled


def test_a_bound_leash_is_the_current_one() -> None:
    leash = ProcessLeash()

    with leash.bound():
        assert ProcessLeash.current() is leash

    assert ProcessLeash.current() is not leash


def test_a_worker_thread_the_call_hands_a_job_to_carries_its_leash() -> None:
    leash = ProcessLeash()
    seen: list[ProcessLeash] = []

    async def serve() -> None:
        await leash.served(lambda: seen.append(ProcessLeash.current()))

    asyncio.run(serve())

    assert seen == [leash]


def test_a_thread_started_by_hand_does_not_carry_the_leash() -> None:
    leash = ProcessLeash()
    seen: list[ProcessLeash] = []

    with leash.bound():
        _in_thread(lambda: seen.append(ProcessLeash.current())).join()

    assert seen[0] is not leash


def test_cancelling_ends_a_bd_that_never_answers(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = _silent_bd(tmp_path, monkeypatch)
    leash = ProcessLeash()
    outcome: list[BaseException] = []

    def work() -> None:
        try:
            ProcessChild(_scope().argv(), leash).output(60)
        except ProcessCancelledError as exc:
            outcome.append(exc)

    worker = _in_thread(work)
    _await(started)

    leash.cancel()
    worker.join(timeout=_JOIN_SECONDS)

    assert not worker.is_alive()
    assert isinstance(outcome[0], ProcessCancelledError)


def test_cancelling_reaches_a_grandchild_holding_the_pipes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, _ = _bd_with_grandchild(tmp_path, monkeypatch)
    leash = ProcessLeash()

    def work() -> None:
        with pytest.raises(ProcessCancelledError):
            ProcessChild(_scope().argv(), leash).output(60)

    worker = _in_thread(work)
    _await(started)

    leash.cancel()
    worker.join(timeout=_JOIN_SECONDS)

    assert not worker.is_alive()


def test_a_timeout_reaches_a_grandchild_holding_the_pipes(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _bd_with_grandchild(tmp_path, monkeypatch)
    raised: list[BaseException] = []

    def work() -> None:
        try:
            ProcessChild(_scope().argv(), ProcessLeash()).output(0.5)
        except subprocess.TimeoutExpired as exc:
            raised.append(exc)

    worker = _in_thread(work)
    worker.join(timeout=_JOIN_SECONDS)

    assert not worker.is_alive()
    assert isinstance(raised[0], subprocess.TimeoutExpired)


def test_a_child_that_will_not_die_is_logged_and_the_wait_still_ends(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    child = ProcessChild(_SLEEP, ProcessLeash())
    ending = ProcessChild.end

    def does_not_end(_child: ProcessChild) -> None:
        return None

    monkeypatch.setattr(ProcessChild, "end", does_not_end)
    monkeypatch.setattr("punt_lux.applets.process_child._REAP_SECONDS", 0.2)

    with caplog.at_level(logging.ERROR), pytest.raises(subprocess.TimeoutExpired):
        child.output(0.2)

    ending(child)
    child.output(5)  # the child is dead now: this waits for it, leaving no zombie
    assert "did not finish after being ended" in caplog.text
    assert str(child.pid) in caplog.text


def test_a_run_under_a_cancelled_leash_never_waits_on_bd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _silent_bd(tmp_path, monkeypatch)
    leash = ProcessLeash()
    leash.cancel()

    with leash.bound(), pytest.raises(ProcessCancelledError):
        BdRun().completed(_scope())


def test_a_run_cancelled_mid_flight_is_cancelled_not_a_bd_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started = _silent_bd(tmp_path, monkeypatch)
    leash = ProcessLeash()
    outcome: list[object] = []

    def work() -> None:
        with leash.bound():
            try:
                outcome.append(BdRun().completed(_scope()))
            except ProcessCancelledError as exc:
                outcome.append(exc)

    worker = _in_thread(work)
    _await(started)

    leash.cancel()
    worker.join(timeout=_JOIN_SECONDS)

    assert isinstance(outcome[0], ProcessCancelledError)


def test_a_run_that_answers_is_its_output(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    script = tmp_path / "bd"
    script.write_text('#!/bin/sh\necho "[]"\n')
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{tmp_path}:/usr/bin:/bin")

    assert isinstance(BdRun().completed(_scope()), BdOutput)


def test_a_cancelled_calls_ended_bd_is_logged_at_debug_not_as_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    started = _silent_bd(tmp_path, monkeypatch)
    leash = ProcessLeash()

    async def serve_then_cancel() -> None:
        job = asyncio.ensure_future(
            leash.served(lambda: BdRun().completed(_scope()) and None)
        )
        while not started.exists():
            await asyncio.sleep(0.02)
        job.cancel()
        await asyncio.gather(job, return_exceptions=True)
        await asyncio.sleep(0.3)

    with caplog.at_level(logging.DEBUG):
        asyncio.run(serve_then_cancel())

    messages = [(r.levelno, r.getMessage()) for r in caplog.records]
    assert any(
        level == logging.DEBUG
        and message.startswith("call was cancelled; child ended: bd list")
        for level, message in messages
    )
    assert all(level < logging.WARNING for level, _ in messages)


class _Rewritable(Protocol):
    """An exit as a writer would see it, were it mutable."""

    returncode: int


def test_the_exit_is_an_immutable_value() -> None:
    exit_ = ProcessChild(_QUICK, ProcessLeash()).output(_JOIN_SECONDS)

    assert isinstance(exit_, ProcessExit)
    assert exit_.returncode == 0
    with pytest.raises(AttributeError):
        # the write the frozen value refuses is the behaviour under test
        cast("_Rewritable", exit_).returncode = 1


def test_a_nonzero_exit_is_a_value_not_an_exception() -> None:
    failing = [sys.executable, "-c", "import sys; sys.exit(3)"]

    exit_ = ProcessChild(failing, ProcessLeash()).output(_JOIN_SECONDS)

    assert exit_.returncode == 3


def _bd_exiting_with_a_grandchild(
    directory: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path]:
    """A ``bd`` that exits 0 at once, leaving a sleeping grandchild on its pipes."""
    started = directory / "started"
    grandchild = directory / "grandchild"
    script = directory / "bd"
    script.write_text(
        f'#!/bin/sh\nsleep 60 &\necho $! > "{grandchild}"\necho $$ > "{started}"\n'
        "exit 0\n"
    )
    script.chmod(0o755)
    monkeypatch.setenv("PATH", f"{directory}:/usr/bin:/bin")
    return started, grandchild


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def test_cancelling_reaches_a_grandchild_that_outlives_an_exited_bd(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    started, grandchild = _bd_exiting_with_a_grandchild(tmp_path, monkeypatch)
    leash = ProcessLeash()
    outcome: list[BaseException] = []

    def work() -> None:
        try:
            ProcessChild(_scope().argv(), leash).output(60)
        except ProcessCancelledError as exc:
            outcome.append(exc)

    worker = _in_thread(work)
    _await(started)
    _await(grandchild)
    # Give bd time to exit: the leader is a zombie, the grandchild holds the pipes.
    waiting = threading.Event()
    waiting.wait(0.3)

    leash.cancel()
    worker.join(timeout=_JOIN_SECONDS)

    assert not worker.is_alive()
    assert isinstance(outcome[0], ProcessCancelledError)
    pid = int(grandchild.read_text())
    gone = threading.Event()
    while _alive(pid) and not gone.wait(0.05):
        pass
    assert not _alive(pid)


def test_a_cancel_that_loses_the_race_with_the_timeout_still_reads_as_cancelled(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    leash = ProcessLeash()
    child = ProcessChild(_SLEEP, leash)
    reaped = ProcessChild.__dict__["_reaped"]

    def cancelled_while_reaping(this: ProcessChild) -> None:
        leash.cancel()
        reaped(this)

    monkeypatch.setattr(ProcessChild, "_reaped", cancelled_while_reaping)

    with pytest.raises(ProcessCancelledError):
        child.output(0.2)


def _is_zombie(pid: int) -> bool:
    state = subprocess.run(
        ["/bin/ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()
    return state.startswith("Z")


def test_ending_a_child_twice_leaves_no_error_once_it_is_a_zombie() -> None:
    child = ProcessChild(_SLEEP, ProcessLeash())
    try:
        child.end()
        gone = threading.Event()
        deadline = 0
        while not _is_zombie(child.pid) and deadline < 200:
            gone.wait(0.05)
            deadline += 1
        assert _is_zombie(child.pid), "the ended child never became a zombie"

        child.end()  # signalling a group of one unreaped zombie is not an error
    finally:
        child.output(10)  # reaps the zombie


def test_a_permission_error_while_the_child_runs_propagates(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    child = ProcessChild(_SLEEP, ProcessLeash())

    def _denied(pgid: int, sig: int) -> None:
        raise PermissionError(pgid)

    try:
        monkeypatch.setattr(os, "killpg", _denied)
        with pytest.raises(PermissionError):
            child.end()
    finally:
        monkeypatch.undo()
        child.end()
        child.output(10)  # reaps the child


def test_a_reap_that_gives_up_closes_the_pipes(
    monkeypatch: pytest.MonkeyPatch, caplog: pytest.LogCaptureFixture
) -> None:
    child = ProcessChild(_SLEEP, ProcessLeash())
    ending = ProcessChild.end

    def does_not_end(_child: ProcessChild) -> None:
        return None

    monkeypatch.setattr(ProcessChild, "end", does_not_end)
    monkeypatch.setattr("punt_lux.applets.process_child._REAP_SECONDS", 0.2)

    with caplog.at_level(logging.ERROR), pytest.raises(subprocess.TimeoutExpired):
        child.output(0.2)

    assert not child.pipes_open
    ending(child)


class TestProcessExit:
    def test_a_zero_status_succeeded(self) -> None:
        assert ProcessExit("[]", "", 0).succeeded

    def test_a_nonzero_status_did_not(self) -> None:
        assert not ProcessExit("", "boom", 3).succeeded

    def test_the_failure_is_the_trimmed_stderr_up_to_the_limit(self) -> None:
        assert ProcessExit("", "  broken pipe \n", 1).failure(6) == "broken"

    def test_a_silent_failure_names_its_status(self) -> None:
        assert ProcessExit("", " \n", 3).failure(200) == "exit 3"
