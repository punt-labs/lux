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
import os
import shutil
import signal
import socket
import subprocess
import sys
import tempfile
import time
from collections.abc import Callable
from pathlib import Path
from typing import Self, final

from punt_lux.client.facade import LuxClient
from punt_lux.pty.terminal_scenes import TerminalScenes
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.operations import OpError
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import SuccessReply
from tests.pty.wire_client import WireClient

GRACE_ENVIRONMENT = "LUX_OWNED_FRAME_GRACE_SECONDS"
HOSTNAME_ENVIRONMENT = "LUX_TEST_HOSTNAME"
_SHIM = Path(__file__).parent / "identity_shim"
_STARTUP_S = 30.0
_LOG_TAIL_LINES = 40
_HELPER_MODULE = "punt_lux.pty.menu_entry"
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


def kill_quietly(pid: int) -> None:
    """SIGKILL ``pid``; a process that is already gone is the goal, not an error."""
    with contextlib.suppress(ProcessLookupError):
        os.kill(pid, signal.SIGKILL)


def _is_alive(pid: int) -> bool:
    """Say whether ``pid`` names a live process (a zombie awaiting reaping counts)."""
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def _process_table() -> list[tuple[int, int, int]]:
    """Return ``(pid, ppid, pgid)`` for every process."""
    listing = subprocess.run(
        ["/bin/ps", "-axo", "pid=,ppid=,pgid="],
        capture_output=True,
        text=True,
        check=True,
    ).stdout
    rows = (line.split() for line in listing.splitlines() if line.strip())
    return [(int(pid), int(ppid), int(pgid)) for pid, ppid, pgid in rows]


class Sandbox:
    """A private ``HOME`` under ``/tmp``, short enough for AF_UNIX paths."""

    _root: Path

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._root = Path(tempfile.mkdtemp(prefix="lxrst-", dir="/tmp"))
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
    def display_socket(self) -> Path:
        """A display socket nothing listens on; the Hub never spawns a Display."""
        return self._root / "display.sock"

    def log_for(self, name: str) -> Path:
        """Return the file the process called ``name`` writes its output to."""
        return self._root / "logs" / f"{name}.log"

    def environment(self, *, hostname: str | None = None) -> dict[str, str]:
        """Return a process environment confined to this sandbox."""
        environment = {
            key: value
            for key, value in os.environ.items()
            if key not in {"LUX_PTY_NO_MENU", "LUX_PTY_SOCKET", "LUX_IN_TERMINAL"}
        }
        environment["HOME"] = str(self._root)
        environment["LUX_SOCKET"] = str(self.display_socket)
        if hostname is not None:
            environment[HOSTNAME_ENVIRONMENT] = hostname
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
    __slots__ = ("_log", "_name", "_process")

    def __new__(
        cls, name: str, argv: list[str], environment: dict[str, str], log: Path
    ) -> Self:
        self = super().__new__(cls)
        self._name = name
        self._log = log
        with log.open("wb") as output:
            self._process = subprocess.Popen(
                argv, env=environment, stdout=output, stderr=subprocess.STDOUT
            )
        return self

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
            self._process.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            self.kill()

    def kill(self) -> None:
        """SIGKILL the process and wait for it; an ended process is left alone."""
        self._process.kill()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self._process.wait(timeout=10)


@final
class HubProcess:
    """A ``luxd-hub`` on an ephemeral loopback port with its own state directory."""

    _sandbox: Sandbox
    _child: ChildProcess
    __slots__ = ("_child", "_sandbox")

    def __new__(cls, sandbox: Sandbox, *, grace_seconds: float | None) -> Self:
        self = super().__new__(cls)
        self._sandbox = sandbox
        environment = sandbox.environment()
        if grace_seconds is not None:
            environment[GRACE_ENVIRONMENT] = str(grace_seconds)
        code = (
            "import sys; from punt_lux.hub.luxd import main; "
            "sys.argv = ['luxd-hub', '--port', '0']; main()"
        )
        self._child = ChildProcess(
            "luxd-hub",
            [sys.executable, "-c", code],
            environment,
            sandbox.log_for("hub"),
        )
        return self

    @property
    def _port_file(self) -> Path:
        return self._sandbox.home / ".punt-labs" / "lux" / "hub.port"

    def wait_listening(self) -> None:
        """Block until the Hub has published its port."""
        self._child.wait_for(self._port_file.exists, "luxd-hub publishing its port")

    def stop(self) -> None:
        """Stop the Hub."""
        self._child.terminate(timeout=15)


@final
class DaemonProcess:
    """One ``luxd-pty`` instance: the daemon, its menu helper and its shells."""

    _sandbox: Sandbox
    _child: ChildProcess
    _known: dict[int, int]  # pid -> process group, of everything seen below the daemon
    __slots__ = ("_child", "_known", "_sandbox")

    def __new__(cls, sandbox: Sandbox, *, hostname: str | None, label: str) -> Self:
        """Start a daemon and wait for it to accept connections.

        A daemon that does not come up is killed before the failure is raised.
        """
        self = super().__new__(cls)
        self._sandbox = sandbox
        self._known = {}
        sandbox.daemon_socket.parent.mkdir(mode=0o700, exist_ok=True)
        self._child = ChildProcess(
            f"luxd-pty {label}",
            [sys.executable, "-c", _DAEMON_MAIN, str(sandbox.daemon_socket)],
            sandbox.environment(hostname=hostname),
            sandbox.log_for(f"daemon-{label}"),
        )
        try:
            self._child.wait_for(self._accepting, "luxd-pty accepting connections")
        except BaseException:
            self._child.kill()
            raise
        return self

    def _accepting(self) -> bool:
        """Say whether this instance accepts connections.

        A killed daemon leaves its socket file behind, so the file's existence
        says nothing about the new instance.
        """
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            try:
                probe.connect(str(self._sandbox.daemon_socket))
            except OSError:
                return False
        return True

    def _note_descendants(self) -> None:
        """Remember every process below the daemon, with its process group.

        A killed daemon's shells are reparented, so the tree can only be read while
        the daemon lives; each sighting is kept for ``reap``.
        """
        table = _process_table()
        frontier = {self._child.pid}
        while frontier:
            found = {(pid, pgid) for pid, ppid, pgid in table if ppid in frontier}
            self._known.update(found)
            frontier = {pid for pid, _ in found}

    def open_terminal(self) -> str:
        """Start a login shell on the daemon and return its session id."""
        client = WireClient(self._sandbox.daemon_socket)
        try:
            hello = HelloRequest(1, WIRE_VERSION, snapshot_version())
            assert isinstance(client.request(hello), SuccessReply)
            reply = client.request(NewRequest(2))
            assert isinstance(reply, SuccessReply), reply
            session = str(reply.result["session"])
        finally:
            client.close()
        self._note_descendants()
        return session

    def helper_pids(self) -> tuple[int, ...]:
        """Return the pids of this daemon's menu helper.

        A helper is a process run as ``-m punt_lux.pty.menu_entry <daemon pid>``:
        the module and the last argument are matched whole, so a daemon whose pid
        is a prefix of another's never claims the other's helper.
        """
        listing = subprocess.run(
            ["/bin/ps", "-axo", "pid=,command="],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        found: list[int] = []
        for line in listing.splitlines():
            pid, _, command = line.strip().partition(" ")
            words = command.split()
            is_helper = (
                "-m" in words
                and words[words.index("-m") + 1 : words.index("-m") + 2]
                == [_HELPER_MODULE]
                and words[-1] == str(self._child.pid)
            )
            if is_helper:
                found.append(int(pid))
        return tuple(found)

    def stop(self) -> None:
        """Stop the daemon the way its supervisor does, with SIGTERM."""
        self._child.terminate(timeout=20)
        assert self._child.has_exited(), self._child.describe("daemon did not stop")

    def kill_with_helper(self) -> None:
        """End the daemon and its helper with SIGKILL, so neither cleans up.

        Raises:
            AssertionError: No helper was found to kill, or the daemon or a helper
                outlived the kill. Without a helper the test would exercise a
                daemon-only death.
        """
        self._note_descendants()
        helpers = self.helper_pids()
        assert helpers, self._child.describe("no menu helper found to kill")
        for pid in helpers:
            kill_quietly(pid)
        self._child.kill()
        assert wait_until(
            lambda: self._child.has_exited() and not self.helper_pids(), 10.0
        ), self._child.describe(f"daemon or helper {helpers} survived SIGKILL")

    def reap(self) -> tuple[int, ...]:
        """Kill everything of this instance and return the pids that would not die.

        The daemon, its helper, and every shell seen below the daemon (each shell's
        whole process group, so a shell that ignores SIGHUP and its children go
        too). Never raises: it runs while a failure is propagating, and must not
        replace it. The caller asserts the result is empty on the success path.
        """
        try:
            self._note_descendants()
            pids = self.helper_pids()
        except (OSError, subprocess.SubprocessError):
            pids = ()
        for pid in pids:
            kill_quietly(pid)
        self._child.kill()
        for pid, pgid in self._known.items():
            with contextlib.suppress(ProcessLookupError, PermissionError):
                os.killpg(pgid, signal.SIGKILL)
            kill_quietly(pid)
        everything = {*self._known, *pids, self._child.pid}
        wait_until(lambda: not any(map(_is_alive, everything)), 10.0)
        return tuple(sorted(pid for pid in everything if _is_alive(pid)))


@final
class HubWindows:
    """The terminal windows and sessions a running Hub holds, read over REST."""

    _client: LuxClient
    _scenes: TerminalScenes
    __slots__ = ("_client", "_scenes")

    def __new__(cls) -> Self:
        """Observe the Hub whose state directory ``HOME`` names."""
        self = super().__new__(cls)
        self._client = LuxClient.for_identity(
            ClientIdentity(kind="cli", name="restart-observer", repo="/restart")
        )
        self._scenes = TerminalScenes()
        return self

    def sessions(self) -> frozenset[str]:
        """Return the session ids of the terminal windows the Hub holds."""
        result = asyncio.run(self._client.scene.ls())
        assert not isinstance(result, OpError), result
        return frozenset(
            self._scenes.session_of(scene.local_id)
            for scene in result.scenes
            if self._scenes.owns(scene.local_id)
        )

    def daemon_hosts(self) -> frozenset[str]:
        """Return the hosts the Hub's terminal-daemon sessions declared."""
        result = asyncio.run(self._client.session.ls())
        assert not isinstance(result, OpError), result
        return frozenset(
            client.identity.host
            for client in result.clients
            if client.identity is not None and client.identity.name == "luxd-pty"
        )
