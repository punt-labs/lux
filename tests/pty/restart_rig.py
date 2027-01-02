"""Real Hub and real terminal daemon processes for the daemon-restart proof.

Everything runs in subprocesses against a private ``HOME`` and a private display
socket name, so nothing touches the operator's Hub, Display or state directory.
The daemon is the production ``luxd-pty`` entry point with its menu helper, and a
session is a real login shell. Each process writes its output to a file in the
sandbox, so a failed run leaves its own evidence.
"""

from __future__ import annotations

import asyncio
import contextlib
import ctypes
import logging
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable, Mapping
from pathlib import Path
from typing import NamedTuple, Protocol, Self, final

from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.pty.maintenance_client import MaintenanceClient
from punt_lux.pty.menu_clients import TerminalClients
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.operations import OpError, SceneList
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import SuccessReply
from tests.pty.wire_client import WireClient

logger = logging.getLogger(__name__)

GRACE_ENVIRONMENT = "LUX_OWNED_FRAME_GRACE_SECONDS"
HOSTNAME_ENVIRONMENT = "LUX_TEST_HOSTNAME"
SHELL_ENVIRONMENT = "LUX_TEST_SHELL"
UNNAMED_ENVIRONMENT = "LUX_TEST_NO_FRIENDLY"
WATCHDOG_ENVIRONMENT = "LUX_TEST_RIG_WATCHDOG"
_SOCKET_PATH_LIMIT = 104  # sun_path on macOS; Linux allows more
_SHIM = Path(__file__).parent / "identity_shim"
_STARTUP_S = 30.0
_PROBE_TIMEOUT_S = 1.0
_LOG_TAIL_LINES = 40
_HELPER_MODULE = "punt_lux.pty.menu_entry"
_HELPER_TITLE = "luxd-pty-menu"
_DAEMON_MAIN = (
    "import sys; from punt_lux.pty.__main__ import PtyEntryPoint; "
    "sys.argv = ['luxd-pty', '--socket', sys.argv[1]]; PtyEntryPoint.main()"
)


def wait_until(check: Callable[[], bool], timeout: float) -> bool:
    """Poll ``check`` until it holds or ``timeout`` seconds pass."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if check():
            return True
        time.sleep(0.05)
    return check()


def accepts_connections(path: Path) -> bool:
    """Say whether a listener at ``path`` accepts a connection within a moment.

    The attempt has its own timeout: a listener with a full backlog blocks a
    connect, and the caller's deadline is only checked between attempts.
    """
    with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
        probe.settimeout(_PROBE_TIMEOUT_S)
        try:
            probe.connect(str(path))
        except OSError:  # a timeout is an OSError too
            return False
    return True


def port_published(path: Path) -> bool:
    """Say whether ``path`` holds a complete port number.

    The Hub creates the file before it writes the port, so existing is not enough.
    """
    try:
        text = path.read_text().strip()
    except OSError:
        return False
    return text.isdigit() and int(text) > 0


def _is_alive(pid: int) -> bool:
    """Say whether ``pid`` names a running process; a zombie is already dead."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        pass
    try:
        state = subprocess.run(
            ["/bin/ps", "-o", "stat=", "-p", str(pid)],
            capture_output=True,
            text=True,
            check=False,
        ).stdout.strip()
    except (OSError, subprocess.SubprocessError):
        return True  # only a zombie or a missing process is dead
    if state.startswith("Z"):
        return False
    if not state:
        # ps listed nothing: the process ended between the two calls, or ps
        # failed. Only the kernel's answer says which.
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            pass
    return True


class _Process(NamedTuple):
    """One row of the process table; ``started`` tells a pid's reuse apart."""

    pid: int
    ppid: int
    pgid: int
    started: str


def _process_table() -> list[_Process]:
    """Return every process, with its parent, process group and start time."""
    listing = subprocess.run(
        ["/bin/ps", "-axo", "pid=,ppid=,pgid=,lstart="],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rows = (line.split(None, 3) for line in listing.splitlines() if line.strip())
    return [_Process(int(pid), int(ppid), int(pgid), s) for pid, ppid, pgid, s in rows]


class UnverifiedReapError(AssertionError):
    """A reap could not read the process table, so it verified and killed nothing.

    The message lists the recorded processes still running; an empty list is not
    a claim that none remain.
    """


class UnsafeKillError(AssertionError):
    """The rig was asked to signal the test run itself."""


class Signaller(Protocol):
    """Whatever kills the processes a ``ProcessFamily`` found."""

    def kill_process(self, pid: int) -> None:
        """SIGKILL one process."""
        ...

    def signal_process(self, pid: int, number: signal.Signals) -> None:
        """Send ``number`` to one process."""
        ...

    def kill_group(self, pgid: int) -> None:
        """SIGKILL one process group."""
        ...


@final
class ProcessGuard:
    """Signals processes, and refuses the test run's own pid and process groups.

    The run's own group is the pytest process, make and the shell job; the
    parent's group is whatever started the run. Neither may ever be signalled.
    """

    _pids: frozenset[int]
    _groups: frozenset[int]
    __slots__ = ("_groups", "_pids")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        parent = os.getppid()
        groups = {0, 1, os.getpgrp()}
        # A parent that is gone has no group to protect.
        with contextlib.suppress(ProcessLookupError):
            groups.add(os.getpgid(parent))
        self._pids = frozenset({0, 1, os.getpid(), parent})
        self._groups = frozenset(groups)
        return self

    def kill_process(self, pid: int) -> None:
        """SIGKILL ``pid``; one that is already gone is the goal, not an error.

        Raises:
            UnsafeKillError: ``pid`` is the test run or its parent.
        """
        self.signal_process(pid, signal.SIGKILL)

    def signal_process(self, pid: int, number: signal.Signals) -> None:
        """Send ``number`` to ``pid``; one that is already gone is not an error.

        Raises:
            UnsafeKillError: ``pid`` is the test run or its parent.
        """
        if pid in self._pids:
            raise UnsafeKillError(
                f"refusing to signal pid {pid}: it is the test run's own"
            )
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.kill(pid, number)

    def kill_group(self, pgid: int) -> None:
        """SIGKILL the process group ``pgid``.

        Raises:
            UnsafeKillError: ``pgid`` is the test run's group or its parent's.
        """
        if pgid in self._groups:
            raise UnsafeKillError(
                f"refusing to signal group {pgid}: it is the run's own"
            )
        with contextlib.suppress(ProcessLookupError, PermissionError):
            os.killpg(pgid, signal.SIGKILL)


class Sandbox:
    """A private ``HOME`` under ``/tmp``, short enough for AF_UNIX paths."""

    _root: Path

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        # Under /tmp, not the per-test TMPDIR: a socket path must stay below
        # the AF_UNIX limit, and a failed run keeps its sandbox as evidence.
        self._root = Path(tempfile.mkdtemp(prefix="lux-rst-", dir="/tmp"))
        socket_path = str(self.daemon_socket)
        if len(socket_path) >= _SOCKET_PATH_LIMIT:
            shutil.rmtree(self._root)
            msg = f"daemon socket path is too long for AF_UNIX: {socket_path}"
            raise ValueError(msg)
        (self._root / "logs").mkdir()
        return self

    @property
    def home(self) -> Path:
        """The ``HOME`` every process in the sandbox runs with."""
        return self._root

    @property
    def daemon_socket(self) -> Path:
        """Where the terminal daemons of this sandbox listen."""
        return self._root / "private" / "pty.sock"

    @property
    def default_socket(self) -> Path:
        """The socket a daemon under this ``HOME`` takes when none is named."""
        return self._root / ".punt-labs" / "lux" / "pty" / "luxd-pty.sock"

    @property
    def display_socket(self) -> Path:
        """A display socket nothing listens on; the Hub never spawns a Display."""
        return self._root / "display.sock"

    def log_for(self, name: str) -> Path:
        """Return the file the process called ``name`` writes its output to."""
        return self._root / "logs" / f"{name}.log"

    def quiet_shell(self) -> Path:
        """Return a login shell that reads no startup file, creating it once.

        The daemon starts ``$SHELL -l`` for the account in the password database,
        and ``-l`` runs the user's profile. This one ignores its arguments and
        runs a bare ``sh``.
        """
        path = self._root / "quiet-shell"
        if not path.exists():
            # ``-s`` makes the shell read commands from the terminal; the script's
            # own path stays in the command line so the rig can find the process.
            # The interpreter is /bin/sh, so the shebang is short on every kernel.
            # ENV names a file an interactive sh would read as a startup file.
            path.write_text('#!/bin/sh\nunset ENV\nexec /bin/sh -s "$0"\n')
            path.chmod(0o700)
        return path

    def environment(
        self,
        *,
        hostname: str | None = None,
        quiet_shell: bool = False,
        unnamed: bool = False,
    ) -> dict[str, str]:
        """Return a process environment confined to this sandbox.

        Every ``LUX_*`` variable of the test run is dropped, so nothing the
        operator or an earlier test exported (a log level, a grace period)
        reaches a child; the rig sets what it needs itself.
        """
        environment = {
            key: value
            for key, value in os.environ.items()
            if not key.startswith("LUX_")
        }
        environment["HOME"] = str(self._root)
        environment["XDG_RUNTIME_DIR"] = str(self._root)
        environment["LUX_SOCKET"] = str(self.display_socket)
        if hostname is not None:
            environment[HOSTNAME_ENVIRONMENT] = hostname
        if quiet_shell:
            environment[SHELL_ENVIRONMENT] = str(self.quiet_shell())
        if unnamed:
            environment[UNNAMED_ENVIRONMENT] = "1"
        if hostname is not None or quiet_shell or unnamed:
            parts = [str(_SHIM), environment.get("PYTHONPATH", "")]
            environment["PYTHONPATH"] = os.pathsep.join(part for part in parts if part)
        return environment

    def remove(self) -> None:
        """Delete the sandbox, retrying while a dying shell still writes into it."""
        for attempt in range(5):
            try:
                shutil.rmtree(self._root)
            except FileNotFoundError:
                return
            except OSError:
                if attempt == 4:
                    raise
                time.sleep(0.2)
            else:
                return


@final
class ChildProcess:
    """A subprocess whose output goes to a file, with cleanup that cannot raise."""

    _name: str
    _log: Path
    _process: subprocess.Popen[bytes]
    _watchdogs: tuple[subprocess.Popen[bytes], ...]  # none where the kernel does it
    __slots__ = ("_log", "_name", "_process", "_watchdogs")

    def __new__(
        cls, name: str, argv: list[str], environment: dict[str, str], log: Path
    ) -> Self:
        self = super().__new__(cls)
        self._name = name
        self._log = log
        with log.open("wb") as output:
            # Its own session, so no signal aimed at this process or its group can
            # reach the test run, and the run's group is never the child's.
            self._process = subprocess.Popen(
                argv,
                env=environment,
                stdout=output,
                stderr=subprocess.STDOUT,
                start_new_session=True,
                preexec_fn=cls._die_with_parent if cls._asks_kernel() else None,
            )
        self._watchdogs = ()
        if not cls._asks_kernel():
            self._watchdogs = (cls._start_watchdog(self._process.pid),)
        return self

    @staticmethod
    def _asks_kernel() -> bool:
        """Say whether the kernel ends the child with the run (Linux only)."""
        return sys.platform == "linux" and not os.environ.get(WATCHDOG_ENVIRONMENT)

    @staticmethod
    def _start_watchdog(child: int) -> subprocess.Popen[bytes]:
        """Start a process that kills the child's group once this run is gone."""
        return subprocess.Popen(
            [
                sys.executable,
                "-m",
                "tests.pty.rig_watchdog",
                str(os.getpid()),
                str(child),
            ],
            cwd=Path(__file__).resolve().parents[2],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            start_new_session=True,
        )

    @staticmethod
    def _die_with_parent() -> None:
        """Ask the kernel to SIGKILL this child when the test run dies.

        A killed run (a cancelled job, a timeout) runs no teardown, and the child
        has a session of its own, so without this it outlives the run for ever.
        Its shells hang up with the daemon, and the menu helper ends with its owner.
        """
        parent = os.getppid()
        ctypes.CDLL(None).prctl(1, signal.SIGKILL)  # PR_SET_PDEATHSIG
        if os.getppid() != parent:  # the run died before the request took effect
            os.kill(os.getpid(), signal.SIGKILL)

    @property
    def pid(self) -> int:
        """The process id."""
        return self._process.pid

    def has_exited(self) -> bool:
        """Say whether the process has ended."""
        return self._process.poll() is not None

    def describe(self, what: str) -> str:
        """Return ``what`` with the process's exit status and the tail of its output."""
        status = self._process.poll()
        state = "still running" if status is None else f"exited with status {status}"
        try:
            lines = self._log.read_text(errors="replace").splitlines()
        except OSError as error:
            lines = [f"<log unreadable: {error}>"]
        tail = "\n".join(lines[-_LOG_TAIL_LINES:])
        return f"{what}: {self._name} {state}; log {self._log}\n{tail}"

    def wait_for(self, check: Callable[[], bool], what: str) -> None:
        """Block until ``check`` holds; fail at once if the process has ended.

        Raises:
            AssertionError: The process exited, or ``what`` did not come about
                within the startup limit.
        """

        def _held_or_dead() -> bool:
            return check() or self.has_exited()

        if wait_until(_held_or_dead, _STARTUP_S) and not self.has_exited():
            return
        raise AssertionError(self.describe(f"{what} did not happen"))

    def terminate(self, timeout: float) -> None:
        """Send SIGTERM and wait; escalate to SIGKILL when it does not end."""
        self._process.terminate()
        try:
            self._wait(timeout)
        except subprocess.TimeoutExpired:
            self.kill()

    def stop_cleanly(self, timeout: float) -> None:
        """Stop with SIGTERM alone; a process that needs SIGKILL has failed.

        The process is killed before the failure is raised, so nothing outlives it.
        A clean stop is exit status 0: a traceback (1) or a death by the signal
        itself (a negative status) is a process that did not handle SIGTERM.

        Raises:
            AssertionError: SIGTERM did not end the process within ``timeout``, or
                it ended with a status other than 0.
        """
        self._process.terminate()
        try:
            status = self._wait(timeout)
        except subprocess.TimeoutExpired:
            self.kill()
            raise AssertionError(
                self.describe(f"SIGTERM did not end it within {timeout:.0f} s")
            ) from None
        assert status == 0, self.describe("SIGTERM did not end it cleanly")

    def stop(self, timeout: float) -> None:
        """Stop with SIGTERM, escalating to SIGKILL, and check it ended.

        Raises:
            AssertionError: The process outlived both signals.
        """
        self.terminate(timeout)
        assert self.has_exited(), self.describe("did not stop")

    def kill(self) -> None:
        """SIGKILL the process and wait for it; an ended process is left alone."""
        self._process.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._wait(10)

    def _wait(self, timeout: float) -> int:
        """Collect the process and then its watchdog; return its exit status."""
        status = self._process.wait(timeout=timeout)
        for watchdog in self._watchdogs:
            watchdog.kill()
            watchdog.wait()
        return status


@final
class ProcessFamily:
    """Every process seen below a root, killed later only if it is still itself.

    A killed root's children are reparented, so the tree can only be read while
    the root lives; each sighting is kept with its process group and start time.
    Before any signal the process is looked up again: a pid or group that now
    belongs to an unrelated process (the numbers are reused) is left alone.
    """

    _root: ChildProcess
    _guard: Signaller
    _seen: dict[int, _Process]
    __slots__ = ("_guard", "_root", "_seen")

    def __new__(cls, root: ChildProcess, guard: Signaller) -> Self:
        self = super().__new__(cls)
        self._root = root
        self._guard = guard
        self._seen = {}
        return self

    def note(self) -> None:
        """Remember every process below the root."""
        table = _process_table()
        frontier = {self._root.pid}
        while frontier:
            found = [row for row in table if row.ppid in frontier]
            self._seen.update({row.pid: row for row in found})
            frontier = {row.pid for row in found}

    def signal_seen(self, pids: Iterable[int], number: signal.Signals) -> None:
        """Send ``number`` to each of ``pids``, processes this family has seen.

        A pid that is gone, or that now belongs to a process with another start
        time (the number was reused), is left alone: the goal is already met.

        Raises:
            AssertionError: A pid was never seen below the root, so nothing proves
                it is the process the caller means.
            UnsafeKillError: A pid is the test run's own.
        """
        table = {row.pid: row for row in _process_table()}
        for pid in pids:
            assert pid in self._seen, f"pid {pid} was never seen below the root"
            if self._is_same(table.get(pid), self._seen[pid]):
                self._guard.signal_process(pid, number)

    def reap(self) -> tuple[int, ...]:
        """Kill the root and everything seen; return the pids that stayed.

        A shell's whole process group goes, so a shell that ignores SIGHUP and
        its children are killed too: members of a verified leader's group are
        signalled by design. The leader is looked up again immediately before
        each signal; one that is no longer itself (the group or pid was reused
        while the root was being killed) is reported, never signalled. Failures
        to read or signal are absorbed: this runs while a test failure propagates
        and must not replace it.

        Raises:
            UnsafeKillError: A target was the test run's own pid or group; every other
                target has been killed first.
            UnverifiedReapError: The process table could not be read, so only the
                root was killed and nothing else could be confirmed.
        """
        refusal: UnsafeKillError | None = None
        try:
            # An exited root's pid may belong to someone else by now; its
            # children are only read while it is the root.
            if not self._root.has_exited():
                self.note()
            table: dict[int, _Process] | None = {
                row.pid: row for row in _process_table()
            }
        except (OSError, subprocess.SubprocessError):
            table = None
        # With no process table nothing seen can be confirmed to be itself, so
        # none is signalled; the ones still running are reported, never dropped.
        ours = {
            pid: seen
            for pid, seen in self._seen.items()
            if table is not None and self._is_same(table.get(pid), seen)
        }
        unverified = set(self._seen) if table is None else set()
        targets = {*ours, self._root.pid}
        self._root.kill()
        for pid, seen in ours.items():
            if not self._is_still(pid, seen):
                unverified.add(pid)
                continue
            for kill, target in (
                (self._guard.kill_group, seen.pgid),
                (self._guard.kill_process, pid),
            ):
                attempt = self._kill(kill, target)
                refusal = refusal or attempt
        wait_until(lambda: not any(map(_is_alive, targets)), 10.0)
        if refusal is not None:
            raise refusal
        survivors = tuple(sorted(pid for pid in targets | unverified if _is_alive(pid)))
        if table is None:
            msg = (
                "the process table was unreadable, so nothing but the root was "
                f"verified or killed; recorded processes still running: {survivors}"
            )
            raise UnverifiedReapError(msg)
        return survivors

    def _is_still(self, pid: int, seen: _Process) -> bool:
        """Say whether ``pid`` is, right now, the process ``seen``."""
        try:
            now = {row.pid: row for row in _process_table()}.get(pid)
        except (OSError, subprocess.SubprocessError):
            return False
        return self._is_same(now, seen)

    @staticmethod
    def _is_same(now: _Process | None, seen: _Process) -> bool:
        """Say whether ``now`` is the process ``seen`` (a reparented one still is)."""
        return now is not None and (now.pgid, now.started) == (seen.pgid, seen.started)

    @staticmethod
    def _kill(kill: Callable[[int], None], target: int) -> UnsafeKillError | None:
        try:
            kill(target)
        except UnsafeKillError as refusal:
            return refusal
        return None


@final
class HubProcess:
    """A ``luxd-hub`` on an ephemeral loopback port with its own state directory."""

    _sandbox: Sandbox
    _child: ChildProcess
    __slots__ = ("_child", "_sandbox")

    def __new__(
        cls,
        sandbox: Sandbox,
        extra_environment: Mapping[str, str],
        *,
        port: int = 0,
        label: str = "hub",
    ) -> Self:
        """Start a Hub whose environment is the sandbox's plus ``extra_environment``."""
        self = super().__new__(cls)
        self._sandbox = sandbox
        environment = {**sandbox.environment(), **extra_environment}
        code = (
            "import sys; from punt_lux.hub.luxd import main; "
            f"sys.argv = ['luxd-hub', '--port', '{port}']; main()"
        )
        self._child = ChildProcess(
            "luxd-hub",
            [sys.executable, "-c", code],
            environment,
            sandbox.log_for(label),
        )
        return self

    @classmethod
    def with_production_grace(cls, sandbox: Sandbox) -> Self:
        """Start a Hub that leaves the grace period at its own default (300 s)."""
        return cls(sandbox, {})

    @classmethod
    def with_grace(cls, sandbox: Sandbox, seconds: float) -> Self:
        """Start a Hub whose owned frames expire ``seconds`` after their owner left."""
        return cls(sandbox, {GRACE_ENVIRONMENT: str(seconds)})

    @property
    def pid(self) -> int:
        """The Hub's process id."""
        return self._child.pid

    @property
    def _port_file(self) -> Path:
        return self._sandbox.home / ".punt-labs" / "lux" / "hub.port"

    def wait_listening(self) -> None:
        """Block until the Hub has published its port."""
        self._child.wait_for(
            lambda: port_published(self._port_file), "luxd-hub publishing its port"
        )

    def wait_serving(self, port: int) -> None:
        """Block until the Hub accepts on ``port``, whoever's port is published."""

        def _accepts() -> bool:
            with socket.socket() as probe:
                probe.settimeout(_PROBE_TIMEOUT_S)
                return probe.connect_ex(("127.0.0.1", port)) == 0

        self._child.wait_for(_accepts, f"{port} accepting connections")

    def kill(self) -> None:
        """SIGKILL the Hub, so it removes none of its files."""
        self._child.kill()

    def stop(self) -> None:
        """Stop the Hub, and check it ended."""
        self._child.stop(timeout=15)


@final
class DaemonProcess:
    """One ``luxd-pty`` instance: the daemon, its menu helper and its shells."""

    _sandbox: Sandbox
    _child: ChildProcess
    _family: ProcessFamily
    _socket: Path
    __slots__ = ("_child", "_family", "_sandbox", "_socket")

    def __new__(
        cls,
        sandbox: Sandbox,
        *,
        hostname: str | None,
        label: str,
        unnamed: bool = False,
        menu: bool = True,
        default_socket: bool = False,
    ) -> Self:
        """Start a daemon and wait for it to accept connections.

        ``unnamed`` starts one that declares no friendly name, as an older release.

        A daemon that does not come up is killed before the failure is raised.
        """
        self = super().__new__(cls)
        self._sandbox = sandbox
        self._socket = (
            sandbox.default_socket if default_socket else sandbox.daemon_socket
        )
        self._socket.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
        environment = sandbox.environment(
            hostname=hostname, quiet_shell=True, unnamed=unnamed
        )
        if not menu:
            environment["LUX_PTY_NO_MENU"] = "1"
        self._child = ChildProcess(
            f"luxd-pty {label}",
            [sys.executable, "-c", _DAEMON_MAIN, str(self._socket)],
            environment,
            sandbox.log_for(f"daemon-{label}"),
        )
        self._family = ProcessFamily(self._child, ProcessGuard())
        try:
            self._child.wait_for(self._accepting, "luxd-pty accepting connections")
        except BaseException as failure:
            # The family, not only the root: a helper that started must not
            # outlive the daemon that never came up.
            try:
                survivors = self._family.reap()
            except (AssertionError, OSError, subprocess.SubprocessError) as error:
                failure.add_note(f"reaping the daemon failed: {error!r}")
            else:
                if survivors:
                    failure.add_note(f"processes outlived the daemon: {survivors}")
            raise
        return self

    @property
    def pid(self) -> int:
        """The daemon's process id."""
        return self._child.pid

    def _accepting(self) -> bool:
        """Say whether this instance accepts connections.

        A killed daemon leaves its socket file behind, so the file's existence
        says nothing about the new instance.
        """
        return accepts_connections(self._socket)

    def open_terminal(self) -> str:
        """Start a shell that reads no startup file; return its session id.

        Raises:
            AssertionError: The daemon did not start the rig's quiet shell, so the
                session would be running the account's own login shell.
        """
        before = self.shell_pids()
        client = WireClient(self._socket)
        try:
            hello = HelloRequest(1, WIRE_VERSION, snapshot_version())
            assert isinstance(client.request(hello), SuccessReply)
            reply = client.request(NewRequest(2))
            assert isinstance(reply, SuccessReply), reply
            session = str(reply.result["session"])
        finally:
            client.close()
        assert wait_until(lambda: len(self.shell_pids()) > len(before), 10.0), (
            self._child.describe("no quiet shell appeared under the daemon")
        )
        self._family.note()
        return session

    def shell_pids(self) -> tuple[int, ...]:
        """Return the pids of this daemon's children that run the quiet shell."""
        listing = subprocess.run(
            ["/bin/ps", "-axww", "-o", "pid=,ppid=,command="],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        quiet = str(self._sandbox.quiet_shell())
        found: list[int] = []
        for line in listing.splitlines():
            fields = line.split(None, 2)
            is_child = len(fields) == 3 and int(fields[1]) == self._child.pid
            if is_child and quiet in fields[2].split():
                found.append(int(fields[0]))
        return tuple(found)

    def helper_pids(self) -> tuple[int, ...]:
        """Return the pids of this daemon's menu helper.

        A child shows as its module until it has named itself.
        """
        listing = subprocess.run(
            ["/bin/ps", "-axww", "-o", "ppid=,pid=,command="],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        found: list[int] = []
        for line in listing.splitlines():
            parent, pid, *words = line.split()
            is_helper = _HELPER_MODULE in words or _HELPER_TITLE in words
            if int(parent) == self._child.pid and is_helper:
                found.append(int(pid))
        return tuple(found)

    def stop(self) -> None:
        """Stop the daemon the way its supervisor does, with SIGTERM alone.

        Raises:
            AssertionError: The daemon needed SIGKILL, so it did not stop cleanly.
        """
        self._child.stop_cleanly(timeout=20)

    def kill_with_helper(self) -> None:
        """End the daemon and its helper with SIGKILL, so neither cleans up.

        The helper watches its owner and takes its windows down the moment the
        owner is gone, within milliseconds, so two kills one after the other are
        no crash of both. The daemon starts the helper in a session of its own,
        so no single group signal reaches both. The helper is frozen with SIGSTOP,
        the daemon is killed, then the frozen helper is: it never runs between
        the two. Each signal goes only to a process seen below the daemon, still
        itself.

        Raises:
            AssertionError: No helper was found to kill, or the daemon or a helper
                outlived the kill. Without a helper the test would exercise a
                daemon-only death.
        """
        self._family.note()
        helpers = self.helper_pids()
        assert helpers, self._child.describe("no menu helper found to kill")
        self._family.signal_seen(helpers, signal.SIGSTOP)
        self._child.kill()
        self._family.signal_seen(helpers, signal.SIGKILL)
        assert wait_until(
            lambda: self._child.has_exited() and not any(map(_is_alive, helpers)),
            10.0,
        ), self._child.describe(f"daemon or helper {helpers} survived SIGKILL")

    def reap(self) -> tuple[int, ...]:
        """Kill everything of this instance and return the pids that would not die.

        The menu helper is a descendant of the daemon, so the family has seen it.

        Raises:
            UnsafeKillError: see ``ProcessFamily.reap``.
        """
        return self._family.reap()


class Reapable(Protocol):
    """A process owner that can kill everything it started."""

    def reap(self) -> tuple[int, ...]:
        """Kill the owner's processes and return the pids that would not die."""
        ...


class ReapReport(NamedTuple):
    """What reaping several owners left behind and what went wrong doing it."""

    survivors: tuple[int, ...]
    errors: tuple[Exception, ...]


def reap_all(owners: Iterable[Reapable]) -> ReapReport:
    """Reap every owner, each on its own: one failing never skips the rest.

    A refused kill (``UnsafeKillError``) and a failed process listing are
    reported; any other exception is a defect and propagates.
    """
    survivors: list[int] = []
    errors: list[Exception] = []
    for owner in owners:
        try:
            survivors.extend(owner.reap())
        except (AssertionError, OSError, subprocess.SubprocessError) as error:
            errors.append(error)
    return ReapReport(tuple(survivors), tuple(errors))


@final
class HubWindows:
    """The terminal windows and sessions a running Hub holds, read over REST."""

    _clients: tuple[LuxClient, ...]
    _scenes: TerminalScenes
    __slots__ = ("_clients", "_scenes")

    def __new__(
        cls, listening: Path, *others: Path, hosts: tuple[str, ...] = ()
    ) -> Self:
        """Read each named service's own inventory, including any simulated hosts."""
        self = super().__new__(cls)
        self._clients = tuple(
            client
            for path in (listening, *others)
            for client in cls._observers(path, hosts)
        )
        self._scenes = TerminalScenes()
        return self

    @staticmethod
    def _observers(listening: Path, hosts: tuple[str, ...]) -> Iterable[LuxClient]:
        """Use the helper's socket identity and the current Hub's maintenance key."""
        local = TerminalClients(EndServer(None), listening).client()
        yield local
        for host in hosts:
            if host != local.identity.host:
                identity = local.identity.model_copy(update={"host": host})
                yield MaintenanceClient.connect(identity)

    async def _inventory(self) -> SceneList:
        """Read each test helper's windows without renewing its lease."""
        results = await asyncio.gather(*(c.scene.ls() for c in self._clients))
        windows = SceneList(scenes=[], frames=[])
        for result in results:
            assert not isinstance(result, OpError), result
            windows.scenes.extend(result.scenes)
            windows.frames.extend(result.frames)
        return windows

    def sessions(self) -> frozenset[str]:
        """Return the session ids of the terminal windows the Hub holds."""
        result = asyncio.run(self._inventory())
        return frozenset(
            self._scenes.session_of(scene.local_id)
            for scene in result.scenes
            if self._scenes.owns(scene.local_id)
        )

    def titles(self) -> list[str]:
        """Return the title of every terminal window frame the Hub holds."""
        result = asyncio.run(self._inventory())
        terminal = {
            scene.scene_id
            for scene in result.scenes
            if self._scenes.owns(scene.local_id)
        }
        return [
            frame.title
            for frame in result.frames
            if terminal.intersection(frame.scene_ids)
        ]

    def window_hosts(self, session: str) -> frozenset[str]:
        """Return the hosts declared by the helpers that own ``session``'s window.

        The owner is the helper session that wrote the window, so this is the
        identity of the helper that actually opened it.
        """
        result = asyncio.run(self._inventory())
        return frozenset(
            owner.identity.host
            for scene in result.scenes
            if self._scenes.owns(scene.local_id)
            and self._scenes.session_of(scene.local_id) == session
            for owner in scene.owners
            if owner.identity is not None
        )


class SessionSource(Protocol):
    """Whatever reports the terminal sessions a Hub holds."""

    def sessions(self) -> frozenset[str]:
        """Return the session ids of the windows held now."""
        ...


@final
class GoneWatch:
    """Records, from a thread of its own, when none of some windows is held any more.

    The poll runs against a source made inside the thread (a client is not shared
    across threads). A source that raises ends the poll; ``stop`` raises that
    error, so the test fails at the Hub query and not later with a timeout.
    """

    _old: frozenset[str]
    _stopped: threading.Event
    _gone_at: float | None
    _failure: Exception | None
    _thread: threading.Thread
    __slots__ = ("_failure", "_gone_at", "_old", "_stopped", "_thread")

    def __new__(
        cls, old: frozenset[str], make_source: Callable[[], SessionSource]
    ) -> Self:
        self = super().__new__(cls)
        self._old = old
        self._stopped = threading.Event()
        self._gone_at = None
        self._failure = None
        self._thread = threading.Thread(
            target=self._poll, args=(make_source,), daemon=True
        )
        self._thread.start()
        return self

    # PY-TS-14: None is "not yet seen gone"; a time would claim it had been.
    @property
    def gone_at(self) -> float | None:
        """The ``time.monotonic`` instant the old windows were first all gone."""
        return self._gone_at

    @property
    def settled(self) -> bool:
        """Say whether the poll ended, having seen the windows gone or failed."""
        return self._gone_at is not None or self._failure is not None

    def stop(self) -> None:
        """Stop polling and join the thread.

        Raises:
            AssertionError: The thread did not end.
            Exception: Whatever the source raised, if it did.
        """
        self._stopped.set()
        self._thread.join(timeout=30)
        assert not self._thread.is_alive(), "the watcher thread did not stop"
        if self._failure is not None:
            raise self._failure

    def _poll(self, make_source: Callable[[], SessionSource]) -> None:
        try:
            source = make_source()
            while not self._stopped.is_set():
                if self._old.isdisjoint(source.sessions()):
                    self._gone_at = time.monotonic()
                    return
                self._stopped.wait(0.1)
        except Exception as failure:
            # Kept for ``stop`` to raise in the test's own thread.
            logger.exception("the Hub watcher's query failed")
            self._failure = failure
