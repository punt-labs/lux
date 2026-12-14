"""Real Hub and real terminal daemon processes for the daemon-restart proof.

Everything runs in subprocesses against a private ``HOME`` and a private display
socket name, so nothing touches the operator's Hub, Display or state directory.
The daemon is the production ``luxd-pty`` entry point with its menu helper, and a
session is a real login shell.
"""

from __future__ import annotations

import asyncio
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
from typing import Self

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


class Sandbox:
    """A private ``HOME`` under ``/tmp``, short enough for AF_UNIX paths."""

    _root: Path

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._root = Path(tempfile.mkdtemp(prefix="lxrst-", dir="/tmp"))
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
            environment["PYTHONPATH"] = os.pathsep.join(
                [str(_SHIM), environment.get("PYTHONPATH", "")]
            )
        return environment

    def remove(self) -> None:
        """Delete the sandbox."""
        shutil.rmtree(self._root, ignore_errors=True)


class HubProcess:
    """A ``luxd-hub`` on an ephemeral loopback port with its own state directory."""

    _sandbox: Sandbox
    _process: subprocess.Popen[bytes]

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
        self._process = subprocess.Popen(
            [sys.executable, "-c", code],
            env=environment,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        return self

    @property
    def _port_file(self) -> Path:
        return self._sandbox.home / ".punt-labs" / "lux" / "hub.port"

    def wait_listening(self) -> None:
        """Block until the Hub has published its port."""
        assert wait_until(self._port_file.exists, _STARTUP_S), "luxd-hub did not start"
        assert self._process.poll() is None, "luxd-hub exited during startup"

    def stop(self) -> None:
        """Stop the Hub."""
        self._process.terminate()
        try:
            self._process.wait(timeout=15)
        except subprocess.TimeoutExpired:
            self._process.kill()
            self._process.wait(timeout=5)


class DaemonProcess:
    """One ``luxd-pty`` instance: the daemon, its menu helper and its shells."""

    _sandbox: Sandbox
    _process: subprocess.Popen[bytes]

    def __new__(cls, sandbox: Sandbox, *, hostname: str | None) -> Self:
        self = super().__new__(cls)
        self._sandbox = sandbox
        sandbox.daemon_socket.parent.mkdir(mode=0o700, exist_ok=True)
        self._process = subprocess.Popen(
            [sys.executable, "-c", _DAEMON_MAIN, str(sandbox.daemon_socket)],
            env=sandbox.environment(hostname=hostname),
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
        )
        assert wait_until(self._accepting, _STARTUP_S), (
            "luxd-pty did not start listening"
        )
        return self

    def _accepting(self) -> bool:
        """Say whether this instance accepts connections.

        A killed daemon leaves its socket file behind, so the file's existence
        says nothing about the new instance.
        """
        assert self._process.poll() is None, "luxd-pty exited during startup"
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as probe:
            try:
                probe.connect(str(self._sandbox.daemon_socket))
            except OSError:
                return False
        return True

    def open_terminal(self) -> str:
        """Start a login shell on the daemon and return its session id."""
        client = WireClient(self._sandbox.daemon_socket)
        try:
            hello = HelloRequest(1, WIRE_VERSION, snapshot_version())
            assert isinstance(client.request(hello), SuccessReply)
            reply = client.request(NewRequest(2))
            assert isinstance(reply, SuccessReply), reply
            return str(reply.result["session"])
        finally:
            client.close()

    def helper_pids(self) -> tuple[int, ...]:
        """Return the pids of this daemon's menu helper."""
        listing = subprocess.run(
            ["/bin/ps", "-axo", "pid=,command="],
            capture_output=True,
            text=True,
            check=True,
        ).stdout
        marker = f"punt_lux.pty.menu_entry {self._process.pid}"
        lines = [line for line in listing.splitlines() if marker in line]
        return tuple(int(line.split(None, 1)[0]) for line in lines)

    def stop(self) -> None:
        """Stop the daemon the way its supervisor does, with SIGTERM."""
        self._process.terminate()
        self._process.wait(timeout=20)

    def kill_with_helper(self) -> None:
        """End the daemon and its helper with SIGKILL, so neither cleans up."""
        for pid in self.helper_pids():
            os.kill(pid, signal.SIGKILL)
        self._process.kill()
        self._process.wait(timeout=10)

    def reap(self) -> None:
        """Make sure nothing of this instance outlives the test."""
        for pid in self.helper_pids():
            os.kill(pid, signal.SIGKILL)
        if self._process.poll() is None:
            self._process.kill()
            self._process.wait(timeout=10)


class HubWindows:
    """The terminal windows a running Hub holds, read over its REST surface."""

    _client: LuxClient
    _scenes: TerminalScenes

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
