"""The restart proof's cleanup finds, kills and reports what it should."""

from __future__ import annotations

import os
import subprocess
import sys
import time
from collections.abc import Iterator
from pathlib import Path
from typing import Self, final

import pytest

from tests.pty import restart_rig
from tests.pty.restart_rig import (
    ChildProcess,
    ProcessFamily,
    ProcessGuard,
    ReapReport,
    Sandbox,
    UnsafeKillError,
    _is_alive,
    reap_all,
    wait_until,
)

# A parent that starts a shell of its own session which ignores SIGHUP, as a
# terminal daemon starts a login shell, and prints the shell's pid.
_PARENT = (
    "import subprocess, sys, time\n"
    "shell = subprocess.Popen(['/bin/sh', '-c', 'trap \"\" HUP; exec sleep 300'],"
    " start_new_session=True)\n"
    "print(shell.pid, flush=True)\n"
    "time.sleep(300)\n"
)


@final
class _Withheld:
    """A guard that signals nothing."""

    def kill_process(self, pid: int) -> None:
        """Do nothing."""

    def kill_group(self, pgid: int) -> None:
        """Do nothing."""


@pytest.fixture
def sandbox() -> Iterator[Sandbox]:
    box = Sandbox()
    yield box
    box.remove()


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _parent_and_shell(sandbox: Sandbox) -> tuple[ChildProcess, int]:
    log = sandbox.log_for("parent")
    parent = ChildProcess("parent", [sys.executable, "-c", _PARENT], {}, log)

    def _printed() -> bool:
        return bool(log.read_text().strip())

    parent.wait_for(_printed, "the parent printing its shell's pid")
    return parent, int(log.read_text().split()[0])


def test_a_shell_that_ignores_sighup_is_killed_and_not_reported(
    sandbox: Sandbox,
) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()

    survivors = family.reap()

    assert (survivors, _alive(shell)) == ((), False)


def test_a_survivor_is_reported_when_the_kill_is_withheld(sandbox: Sandbox) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, _Withheld())
    family.note()
    try:
        survivors = family.reap()
        assert survivors == (shell,)
    finally:
        ProcessFamily(parent, ProcessGuard()).reap(extra=[shell])


def test_a_recycled_pid_is_left_alone(sandbox: Sandbox) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()
    parent.kill()  # the shell is reparented, so ``reap`` cannot re-read its start
    family._seen[shell] = family._seen[shell]._replace(started="not its start time")
    try:
        family.reap()
        assert _alive(shell)
    finally:
        ProcessGuard().kill_process(shell)


def test_the_guard_refuses_the_test_runs_own_pid_and_groups() -> None:
    guard = ProcessGuard()
    refused = []
    for kill, target in (
        (guard.kill_process, os.getpid()),
        (guard.kill_process, os.getppid()),
        (guard.kill_group, os.getpgrp()),
        (guard.kill_group, os.getpgid(os.getppid())),
    ):
        with pytest.raises(UnsafeKillError):
            kill(target)
        refused.append(target)
    assert len(refused) == 4


def test_a_child_runs_in_a_group_of_its_own(sandbox: Sandbox) -> None:
    parent, _shell = _parent_and_shell(sandbox)
    try:
        assert os.getpgid(parent.pid) not in {os.getpgrp(), os.getpgid(os.getppid())}
    finally:
        ProcessFamily(parent, ProcessGuard()).reap()


def test_a_reaped_family_leaves_nothing_behind_even_without_a_shell(
    sandbox: Sandbox,
) -> None:
    log = Path(sandbox.log_for("idle"))
    idle = ChildProcess(
        "idle", [sys.executable, "-c", "import time; time.sleep(300)"], {}, log
    )
    time.sleep(0.1)

    assert ProcessFamily(idle, ProcessGuard()).reap() == ()
    assert wait_until(idle.has_exited, 5.0)


def test_a_zombie_is_not_alive(sandbox: Sandbox) -> None:
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(300)"])
    try:
        child.kill()  # not waited for: it stays a zombie until ``wait``
        zombie = wait_until(
            lambda: (
                subprocess.run(
                    ["/bin/ps", "-o", "stat=", "-p", str(child.pid)],
                    capture_output=True,
                    text=True,
                    check=False,
                ).stdout.strip()[:1]
                == "Z"
            ),
            10.0,
        )
        assert zombie, "the killed child never became a zombie"
        assert not _is_alive(child.pid)
    finally:
        child.wait()


def test_a_running_process_is_alive(sandbox: Sandbox) -> None:
    assert _is_alive(os.getpid())


_IGNORES_SIGTERM = (
    "import pathlib, signal, sys, time\n"
    "signal.signal(signal.SIGTERM, signal.SIG_IGN)\n"
    "pathlib.Path(sys.argv[1]).write_text('ready')\n"
    "time.sleep(300)\n"
)


def test_a_clean_stop_fails_when_sigterm_does_not_end_the_process(
    sandbox: Sandbox,
) -> None:
    ready = sandbox.log_for("ready")
    stubborn = ChildProcess(
        "stubborn",
        [sys.executable, "-c", _IGNORES_SIGTERM, str(ready)],
        {},
        sandbox.log_for("stubborn"),
    )
    stubborn.wait_for(ready.exists, "the process ignoring SIGTERM")

    with pytest.raises(AssertionError, match="SIGTERM did not end it"):
        stubborn.stop_cleanly(timeout=0.5)

    assert stubborn.has_exited(), "the failed clean stop must still end the process"


def test_a_process_that_exits_on_sigterm_stops_cleanly(sandbox: Sandbox) -> None:
    idle = ChildProcess(
        "idle",
        [sys.executable, "-c", "import time; time.sleep(300)"],
        {},
        sandbox.log_for("idle"),
    )
    time.sleep(0.2)

    idle.stop_cleanly(timeout=10)

    assert idle.has_exited()


def test_the_rig_environment_drops_every_lux_variable_of_the_run(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("LUX_OWNED_FRAME_GRACE_SECONDS", "1")
    monkeypatch.setenv("LUX_LOG_LEVEL", "CRITICAL")

    environment = sandbox.environment()

    assert sorted(key for key in environment if key.startswith("LUX_")) == [
        "LUX_SOCKET"
    ]


def test_the_quiet_shell_runs_a_bare_sh_that_reads_no_startup_file(
    sandbox: Sandbox,
) -> None:
    shell = sandbox.quiet_shell()

    result = subprocess.run(
        [str(shell), "-l"],
        input="echo $0 $ENV$PS1\n",
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.stdout.split() == ["/bin/sh"], result


@final
class _Refusing:
    """A guard that refuses one pid and kills every other process."""

    _refused: int
    _real: ProcessGuard

    def __new__(cls, refused: int) -> Self:
        self = super().__new__(cls)
        self._refused = refused
        self._real = ProcessGuard()
        return self

    def kill_process(self, pid: int) -> None:
        if pid == self._refused:
            raise UnsafeKillError(f"refused {pid}")
        self._real.kill_process(pid)

    def kill_group(self, pgid: int) -> None:
        self._real.kill_group(pgid)


def test_a_refused_target_does_not_spare_the_ones_after_it(sandbox: Sandbox) -> None:
    idle = ChildProcess(
        "idle",
        [sys.executable, "-c", "import time; time.sleep(300)"],
        {},
        sandbox.log_for("idle"),
    )
    spared = subprocess.Popen(["/bin/sleep", "300"])
    victim = subprocess.Popen(["/bin/sleep", "300"])
    try:
        family = ProcessFamily(idle, _Refusing(spared.pid))

        with pytest.raises(UnsafeKillError):
            family.reap(extra=[spared.pid, victim.pid])

        assert victim.wait(timeout=10) is not None, "the target after the refusal"
        assert spared.poll() is None, "the refused target must be left alone"
    finally:
        spared.kill()
        spared.wait()
        victim.kill()
        victim.wait()


def test_an_unreadable_process_table_reports_what_it_could_not_kill(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()

    def _unreadable() -> list[object]:
        raise OSError("ps unavailable")

    monkeypatch.setattr(restart_rig, "_process_table", _unreadable)
    try:
        survivors = family.reap()
        assert survivors == (shell,)
    finally:
        monkeypatch.undo()
        ProcessFamily(parent, ProcessGuard()).reap(extra=[shell])


def test_a_failed_ps_does_not_make_a_running_process_dead(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _failing_ps(
        *args: object, **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args=[], returncode=1, stdout="")

    monkeypatch.setattr("subprocess.run", _failing_ps)

    assert _is_alive(os.getpid())


def test_an_unrunnable_ps_does_not_make_a_running_process_dead(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _missing_ps(
        *args: object, **kwargs: object
    ) -> subprocess.CompletedProcess[str]:
        raise FileNotFoundError("/bin/ps")

    monkeypatch.setattr("subprocess.run", _missing_ps)

    assert _is_alive(os.getpid())


@final
class _Owner:
    """An owner whose ``reap`` returns survivors or raises."""

    _outcome: tuple[int, ...] | Exception

    def __new__(cls, outcome: tuple[int, ...] | Exception) -> Self:
        self = super().__new__(cls)
        self._outcome = outcome
        return self

    def reap(self) -> tuple[int, ...]:
        if isinstance(self._outcome, Exception):
            raise self._outcome
        return self._outcome


def test_a_failing_reap_does_not_skip_the_owners_after_it() -> None:
    refusal = UnsafeKillError("refused")

    report = reap_all([_Owner((1,)), _Owner(refusal), _Owner((7,))])

    assert report == ReapReport(survivors=(1, 7), errors=(refusal,))


def test_the_guard_survives_a_parent_that_is_gone(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def _gone(pid: int) -> int:
        raise ProcessLookupError(pid)

    monkeypatch.setattr("os.getpgid", _gone)

    guard = ProcessGuard()

    with pytest.raises(UnsafeKillError):
        guard.kill_group(os.getpgrp())


def test_the_quiet_shell_has_a_short_shebang(sandbox: Sandbox) -> None:
    first_line = sandbox.quiet_shell().read_text().splitlines()[0]

    assert first_line == "#!/bin/sh"


def test_a_root_that_has_exited_is_not_read_again_at_reap(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    idle = ChildProcess(
        "idle",
        [sys.executable, "-c", "import time; time.sleep(300)"],
        {},
        sandbox.log_for("idle"),
    )
    family = ProcessFamily(idle, ProcessGuard())
    idle.kill()
    reads: list[int] = []

    def _note(_family: ProcessFamily) -> None:
        reads.append(idle.pid)

    monkeypatch.setattr(ProcessFamily, "note", _note)

    family.reap()

    assert reads == [], "reap re-read the children of a root that had exited"
