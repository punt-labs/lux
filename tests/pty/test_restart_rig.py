"""The restart proof's cleanup finds, kills and reports what it should."""

from __future__ import annotations

import contextlib
import os
import signal
import socket
import subprocess
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Self, final

import pytest

from tests.pty import restart_rig
from tests.pty.restart_rig import (
    ChildProcess,
    DaemonProcess,
    GoneWatch,
    HubProcess,
    ProcessFamily,
    ProcessGuard,
    ReapReport,
    Sandbox,
    UnsafeKillError,
    UnverifiedReapError,
    _is_alive,
    accepts_connections,
    port_published,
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

    def signal_process(self, pid: int, number: signal.Signals) -> None:
        """Do nothing."""

    def kill_group(self, pgid: int) -> None:
        """Do nothing."""


@pytest.fixture
def sandbox() -> Iterator[Sandbox]:
    box = Sandbox()
    yield box
    box.remove()


def _reap_for_real(parent: ChildProcess) -> None:
    """Kill the parent and its shell with a guard that signals."""
    family = ProcessFamily(parent, ProcessGuard())
    family.note()
    family.reap()


def _started(child: ChildProcess, check: Callable[[], bool], what: str) -> None:
    """Wait for ``check``; a child that never gets there is reaped before the failure.

    A test's helper process is started before the test owns it; if the wait
    fails, nothing else will clean it up.
    """
    try:
        child.wait_for(check, what)
    except BaseException:
        _reap_for_real(child)
        raise


def _parent_and_shell(sandbox: Sandbox) -> tuple[ChildProcess, int]:
    log = sandbox.log_for("parent")
    parent = ChildProcess("parent", [sys.executable, "-c", _PARENT], {}, log)

    def _printed() -> bool:
        return bool(log.read_text().strip())

    _started(parent, _printed, "the parent printing its shell's pid")
    return parent, int(log.read_text().split()[0])


def test_a_shell_that_ignores_sighup_is_killed_and_not_reported(
    sandbox: Sandbox,
) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()

    survivors = family.reap()

    assert (survivors, _is_alive(shell)) == ((), False)


def test_a_survivor_is_reported_when_the_kill_is_withheld(sandbox: Sandbox) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, _Withheld())
    family.note()
    try:
        survivors = family.reap()
        assert survivors == (shell,)
    finally:
        # The first reap killed the parent and the withheld guard spared the
        # shell, now reparented: end the two processes this test started, by the
        # pids held since the start.
        ProcessGuard().kill_process(shell)
        parent.kill()
    assert wait_until(lambda: not _is_alive(shell), 10.0), "the shell outlived the test"
    assert parent.has_exited(), "the parent outlived the test"


def test_a_recycled_pid_is_left_alone(sandbox: Sandbox) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()
    parent.kill()  # the shell is reparented, so ``reap`` cannot re-read its start
    family._seen[shell] = family._seen[shell]._replace(started="not its start time")
    try:
        family.reap()
        assert _is_alive(shell)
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


_DEFAULT_ON_SIGTERM = (
    "import pathlib, sys, time\n"
    "pathlib.Path(sys.argv[1]).write_text('ready')\n"
    "time.sleep(300)\n"
)
_EXITS_ON_SIGTERM = (
    "import pathlib, signal, sys, time\n"
    "signal.signal(signal.SIGTERM, lambda *_: sys.exit({status}))\n"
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
    _started(stubborn, ready.exists, "the process ignoring SIGTERM")

    with pytest.raises(AssertionError, match="SIGTERM did not end it"):
        stubborn.stop_cleanly(timeout=0.5)

    assert stubborn.has_exited(), "the failed clean stop must still end the process"


def test_a_process_that_exits_on_sigterm_stops_cleanly(sandbox: Sandbox) -> None:
    ready = sandbox.log_for("handled-ready")
    handled = ChildProcess(
        "handled",
        [sys.executable, "-c", _EXITS_ON_SIGTERM.format(status=0), str(ready)],
        {},
        sandbox.log_for("handled"),
    )
    _started(handled, ready.exists, "the process handling SIGTERM")

    handled.stop_cleanly(timeout=10)

    assert handled.has_exited()


@pytest.mark.parametrize("status", [1, 3])
def test_a_process_that_exits_nonzero_on_sigterm_has_not_stopped_cleanly(
    sandbox: Sandbox, status: int
) -> None:
    ready = sandbox.log_for("failing-ready")
    failing = ChildProcess(
        "failing",
        [sys.executable, "-c", _EXITS_ON_SIGTERM.format(status=status), str(ready)],
        {},
        sandbox.log_for("failing"),
    )
    _started(failing, ready.exists, "the process handling SIGTERM")

    with pytest.raises(AssertionError, match="did not end it cleanly"):
        failing.stop_cleanly(timeout=10)


def test_a_process_killed_by_sigterm_itself_has_not_stopped_cleanly(
    sandbox: Sandbox,
) -> None:
    ready = sandbox.log_for("default-ready")
    default = ChildProcess(
        "default",
        [
            sys.executable,
            "-c",
            _DEFAULT_ON_SIGTERM,
            str(ready),
        ],
        {},
        sandbox.log_for("default"),
    )
    _started(default, ready.exists, "the process with the default SIGTERM action")

    with pytest.raises(AssertionError, match="did not end it cleanly"):
        default.stop_cleanly(timeout=10)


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
        input='echo "$0|$ENV|"\n',
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
    )

    assert result.stdout.split() == ["/bin/sh||"], result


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

    def signal_process(self, pid: int, number: signal.Signals) -> None:
        self._real.signal_process(pid, number)

    def kill_group(self, pgid: int) -> None:
        # A shell is its own group leader: refuse its group as well as the pid.
        if pgid == self._refused:
            raise UnsafeKillError(f"refused group {pgid}")
        self._real.kill_group(pgid)


_TWO_SHELLS = (
    "import subprocess, sys, time\n"
    "shells = [subprocess.Popen(['/bin/sleep', '300'], start_new_session=True)"
    " for _ in range(2)]\n"
    "print(shells[0].pid, shells[1].pid, flush=True)\n"
    "time.sleep(300)\n"
)


def test_a_refused_target_does_not_spare_the_ones_after_it(sandbox: Sandbox) -> None:
    log = sandbox.log_for("two-shells")
    parent = ChildProcess("two-shells", [sys.executable, "-c", _TWO_SHELLS], {}, log)
    _started(parent, lambda: bool(log.read_text().strip()), "the shells' pids")
    spared, victim = (int(word) for word in log.read_text().split()[:2])
    family = ProcessFamily(parent, _Refusing(spared))
    family.note()
    try:
        with pytest.raises(UnsafeKillError):
            family.reap()

        assert wait_until(lambda: not _is_alive(victim), 10.0), "the other target"
        assert _is_alive(spared), "the refused target must be left alone"
    finally:
        ProcessGuard().kill_process(spared)
        ProcessGuard().kill_process(victim)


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
        with pytest.raises(UnverifiedReapError, match=str(shell)):
            family.reap()
    finally:
        monkeypatch.undo()
        family.reap()  # the same family, ps working again: it still knows the shell
    assert wait_until(lambda: not _is_alive(shell), 10.0), "the shell was left running"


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


def test_the_quiet_shell_does_not_pass_on_a_startup_file_through_env(
    sandbox: Sandbox,
) -> None:
    result = subprocess.run(
        [str(sandbox.quiet_shell()), "-l"],
        input='echo "[${ENV}]"\n',
        capture_output=True,
        text=True,
        timeout=10,
        check=False,
        env={"ENV": "/etc/profile", "PATH": os.environ["PATH"]},
    )

    assert result.stdout.split() == ["[]"], result


def test_a_pid_never_seen_below_the_root_is_not_signalled(sandbox: Sandbox) -> None:
    parent, _shell = _parent_and_shell(sandbox)
    stranger = subprocess.Popen(["/bin/sleep", "300"])
    try:
        family = ProcessFamily(parent, ProcessGuard())
        family.note()

        with pytest.raises(AssertionError, match="never seen"):
            family.signal_seen([stranger.pid], signal.SIGKILL)

        assert stranger.poll() is None
    finally:
        stranger.kill()
        stranger.wait()
        _reap_for_real(parent)


def test_a_seen_pid_is_signalled(sandbox: Sandbox) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()
    try:
        family.signal_seen([shell], signal.SIGKILL)

        assert wait_until(lambda: not _is_alive(shell), 10.0)
    finally:
        _reap_for_real(parent)


def test_a_seen_pid_that_is_now_another_process_is_left_alone(
    sandbox: Sandbox,
) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()
    family._seen[shell] = family._seen[shell]._replace(started="not its start time")
    try:
        family.signal_seen([shell], signal.SIGKILL)

        assert _is_alive(shell)
    finally:
        ProcessGuard().kill_process(shell)
        _reap_for_real(parent)


def _state(pid: int) -> str:
    return subprocess.run(
        ["/bin/ps", "-o", "stat=", "-p", str(pid)],
        capture_output=True,
        text=True,
        check=False,
    ).stdout.strip()


def test_a_stopped_pid_is_frozen_not_killed(sandbox: Sandbox) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()
    try:
        family.signal_seen([shell], signal.SIGSTOP)

        assert wait_until(lambda: _state(shell).startswith("T"), 10.0)
    finally:
        ProcessGuard().kill_process(shell)
        _reap_for_real(parent)


def test_a_leader_that_is_no_longer_itself_at_the_signal_is_reported_not_killed(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    parent, shell = _parent_and_shell(sandbox)
    family = ProcessFamily(parent, ProcessGuard())
    family.note()
    real_table = restart_rig._process_table
    calls: list[int] = []

    def _reused_after_the_snapshot() -> list[restart_rig._Process]:
        calls.append(1)
        rows = real_table()
        if len(calls) <= 2:  # note, then the snapshot reap verifies against
            return rows
        return [
            row._replace(started="reused") if row.pid == shell else row for row in rows
        ]

    monkeypatch.setattr(restart_rig, "_process_table", _reused_after_the_snapshot)
    try:
        survivors = family.reap()

        assert survivors == (shell,)
        assert _is_alive(shell), "a leader that changed under reap was signalled"
    finally:
        monkeypatch.undo()
        ProcessGuard().kill_process(shell)
        _reap_for_real(parent)


def test_a_daemon_that_never_accepts_is_reaped_as_a_family(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    reaped: list[ProcessFamily] = []
    real_reap = ProcessFamily.reap

    def _recording_reap(self: ProcessFamily) -> tuple[int, ...]:
        reaped.append(self)
        return real_reap(self)

    monkeypatch.setattr(ProcessFamily, "reap", _recording_reap)

    def _never(_daemon: DaemonProcess) -> bool:
        return False

    monkeypatch.setattr(DaemonProcess, "_accepting", _never)
    monkeypatch.setattr(restart_rig, "_STARTUP_S", 3.0)

    with pytest.raises(AssertionError, match="did not happen"):
        DaemonProcess(sandbox, hostname=None, label="never")

    assert len(reaped) == 1, "the failed start killed the root but not the family"


def test_a_listener_that_never_accepts_does_not_block_the_probe(
    sandbox: Sandbox,
) -> None:
    path = sandbox.home / "full.sock"
    listener = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
    clients: list[socket.socket] = []
    try:
        listener.bind(str(path))
        listener.listen(0)
        for _ in range(4):  # fill the backlog; none of these is accepted
            client = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
            client.setblocking(False)
            clients.append(client)
            with contextlib.suppress(OSError):
                client.connect(str(path))
        started = time.monotonic()

        accepts_connections(path)

        assert time.monotonic() - started < 10.0
    finally:
        for client in clients:
            client.close()
        listener.close()


def test_a_listener_that_accepts_is_reported_as_accepting(sandbox: Sandbox) -> None:
    path = sandbox.home / "open.sock"
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as listener:
        listener.bind(str(path))
        listener.listen(1)

        assert accepts_connections(path)


def test_nothing_listening_is_not_accepting(sandbox: Sandbox) -> None:
    assert not accepts_connections(sandbox.home / "nobody.sock")


@pytest.mark.parametrize(
    ("content", "published"),
    [(None, False), ("", False), ("not a port", False), ("0", False), ("8431", True)],
)
def test_a_port_file_is_published_only_once_it_holds_a_port(
    sandbox: Sandbox, content: str | None, published: bool
) -> None:
    path = sandbox.home / "hub.port"
    if content is not None:
        path.write_text(content)

    assert port_published(path) is published


def test_an_unreadable_table_is_not_reported_as_no_survivors(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    idle = ChildProcess(
        "idle",
        [sys.executable, "-c", "import time; time.sleep(300)"],
        {},
        sandbox.log_for("idle"),
    )
    family = ProcessFamily(idle, ProcessGuard())

    def _unreadable() -> list[object]:
        raise OSError("ps unavailable")

    monkeypatch.setattr(restart_rig, "_process_table", _unreadable)
    try:
        with pytest.raises(UnverifiedReapError, match="unreadable"):
            family.reap()
    finally:
        monkeypatch.undo()
        idle.kill()


@final
class _Source:
    """A session source that answers from a script, then optionally raises."""

    _answers: list[frozenset[str]]
    _failure: Exception | None

    def __new__(
        cls, answers: list[frozenset[str]], failure: Exception | None = None
    ) -> Self:
        self = super().__new__(cls)
        self._answers = answers
        self._failure = failure
        return self

    def sessions(self) -> frozenset[str]:
        if self._answers:
            return self._answers.pop(0)
        if self._failure is not None:
            raise self._failure
        return frozenset()


def test_a_watch_records_when_the_windows_are_gone() -> None:
    old = frozenset({"a", "b"})
    watch = GoneWatch(old, lambda: _Source([old, old, frozenset()]))

    assert wait_until(lambda: watch.settled, 10.0)
    watch.stop()

    assert watch.gone_at is not None


def test_a_hub_query_that_raises_surfaces_at_stop_not_as_a_timeout() -> None:
    watch = GoneWatch(
        frozenset({"a"}),
        lambda: _Source([frozenset({"a"})], failure=OSError("hub unreachable")),
    )

    assert wait_until(lambda: watch.settled, 10.0), "the failure did not end the poll"
    with pytest.raises(OSError, match="hub unreachable"):
        watch.stop()
    assert watch.gone_at is None


def test_hub_processes_are_started_by_named_constructors(
    sandbox: Sandbox, monkeypatch: pytest.MonkeyPatch
) -> None:
    started: list[dict[str, str]] = []

    def _record(
        name: str, argv: list[str], environment: dict[str, str], log: Path
    ) -> None:
        started.append(environment)
        raise RuntimeError("stop before spawning")

    monkeypatch.setattr(restart_rig, "ChildProcess", _record)
    with pytest.raises(RuntimeError):
        HubProcess.with_production_grace(sandbox)
    with pytest.raises(RuntimeError):
        HubProcess.with_grace(sandbox, 3.0)

    production, short = started
    assert "LUX_OWNED_FRAME_GRACE_SECONDS" not in production
    assert short["LUX_OWNED_FRAME_GRACE_SECONDS"] == "3.0"
