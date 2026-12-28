"""A real terminal daemon in a private home, restarted by the real command."""

from __future__ import annotations

import contextlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
from collections.abc import Generator
from contextlib import contextmanager
from pathlib import Path
from typing import Self, final

from punt_lux.terminal.snapshot import (
    restore_binary,
    screen_rows,
    snapshot_version,
)
from punt_lux.wire.stream.attach import AttachRequest
from punt_lux.wire.stream.control import WIRE_VERSION, ControlRequest
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_requests import ListRequest
from tests.pty.daemon_readiness import DaemonLogs
from tests.pty.private_account import private_account
from tests.pty.wire_client import WireClient

_MAIN = "PtyEntryPoint.main()\n"
# What an installed ``luxd-pty`` console script does; a test may rewrite it.
_SCRIPT = """#!{python}
from punt_lux.pty.__main__ import PtyEntryPoint
from tests.pty.private_account import require_private_account

require_private_account()
PtyEntryPoint.main()
"""

# Stands in for ``systemctl --user restart``: end the daemon, then start another.
_SUPERVISOR = """#!{python}
import json, os, signal, subprocess, sys, time
from pathlib import Path

if "is-active" in sys.argv:
    last = json.loads(Path({pids!r}).read_text())[-1]
    stat = Path(f"/proc/{{last}}/stat")
    running = stat.exists() and stat.read_text().rsplit(")", 1)[1].split()[0] != "Z"
    print("active" if running else "inactive")
if "restart" in sys.argv or "disable" in sys.argv:
    owned = Path({pids!r})
    old = json.loads(owned.read_text())[-1]
    try:
        os.kill(old, signal.SIGTERM)
    except ProcessLookupError:
        pass
    for _ in range(500):
        try:
            state = Path(f"/proc/{{old}}/stat").read_text().rsplit(")", 1)[1].split()[0]
        except OSError:
            break
        if state == "Z":
            break
        time.sleep(0.02)
if "restart" in sys.argv:
    with open({log!r}, "ab") as log:
        new = subprocess.Popen(
            {command!r}, start_new_session=True, stderr=log, stdout=log
        )
    owned.write_text(json.dumps([*json.loads(owned.read_text()), new.pid]))
"""


@final
class HandoverRig:
    """One daemon process whose home, socket and supervisor bus are private."""

    _root: Path
    _process: subprocess.Popen[bytes]
    _environment: dict[str, str]
    _next_id: int

    def __new__(
        cls, root: Path, *, launchers: str = "", prelude: str = "", menu: bool = False
    ) -> Self:
        self = super().__new__(cls)
        self._root = root
        self._next_id = 0
        home = root / "home"
        home.mkdir(mode=0o700)
        environment = dict(os.environ)
        # No session bus and a private runtime directory: a restart that falls
        # back to the supervisor must never reach the developer's own services.
        environment.pop("DBUS_SESSION_BUS_ADDRESS", None)
        environment.pop("LUX_IN_TERMINAL", None)
        environment.pop("LUX_PTY_SOCKET", None)
        environment.update(private_account(home))
        environment.update(XDG_RUNTIME_DIR=str(root), LUX_PTY_NO_MENU="1")
        if menu:
            del environment["LUX_PTY_NO_MENU"]
        self._environment = environment
        if launchers:
            self.state.mkdir(parents=True, mode=0o700)
            (self.state / "terminals.toml").write_text(launchers)
        script = _SCRIPT.format(python=sys.executable)
        self.build.write_text(script.replace(_MAIN, f"{prelude}\n{_MAIN}"))
        self.build.chmod(0o700)
        self._install_supervisor()
        logs = DaemonLogs(root)
        with logs.out_path.open("wb") as out, logs.err_path.open("wb") as err:
            self._process = subprocess.Popen(
                [str(self.build), "--socket", str(self.socket)],
                stdout=out,
                stderr=err,
                env=environment,
            )
        self._supervised.write_text(json.dumps([self.pid]))
        self._wait_listening()
        return self

    @property
    def pid(self) -> int:
        return self._process.pid

    @property
    def state(self) -> Path:
        """Lux's state folder in this daemon's home."""
        return self._root / "home" / ".punt-labs" / "lux"

    @property
    def build(self) -> Path:
        """The installed ``luxd-pty``: what a hand-over rehearses and runs."""
        return self._root / "luxd-pty"

    @property
    def socket(self) -> Path:
        return self.state / "pty" / "luxd-pty.sock"

    @property
    def running(self) -> bool:
        return self._process.poll() is None

    @property
    def unit(self) -> Path:
        """The supervisor registration ``uninstall`` removes."""
        home = Path(self._environment["HOME"])
        return home / ".config" / "systemd" / "user" / "luxd-pty.service"

    def disown(self) -> None:
        """Make the daemon one the supervisor did not start and calls inactive."""
        self._supervised.write_text(json.dumps([999_999_999]))

    def candidates(self) -> list[int]:
        """The daemon's child processes: with no menu or shell, a rehearsal."""
        platform: str = sys.platform
        if platform == "darwin":
            listing = subprocess.run(
                ["/bin/ps", "-axo", "pid=,ppid="],
                capture_output=True,
                text=True,
                check=True,
                timeout=5,
            )
            pairs = (line.split() for line in listing.stdout.splitlines())
            return [int(pid) for pid, parent in pairs if int(parent) == self.pid]
        tasks = Path(f"/proc/{self.pid}/task/{self.pid}/children")
        return [int(pid) for pid in tasks.read_text().split()]

    def replace_build(self, prelude: str) -> None:
        """Install a build that runs ``prelude`` before the daemon's entry point."""
        script = self.build.read_text()
        self.build.write_text(script.replace(_MAIN, f"{prelude}\n{_MAIN}"))

    def command(
        self, *arguments: str, **shell: str
    ) -> subprocess.CompletedProcess[str]:
        """Run ``lux terminal ...`` as the user of this daemon would."""
        return subprocess.run(
            [sys.executable, "-m", "punt_lux.cli", "terminal", *arguments],
            env={**self._environment, **shell},
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )

    def second_daemon(self) -> subprocess.CompletedProcess[str]:
        """Start another daemon on the same socket, as a second start would."""
        return subprocess.run(
            [str(self.build), "--socket", str(self.socket)],
            env=self._environment,
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )

    def exit_status(self) -> int:
        """Wait for the daemon to end and return its status."""
        return self._process.wait(timeout=10)

    def new(
        self,
        label: str = "",
        *,
        launcher: str = "",
        cols: int = 80,
        rows: int = 24,
        token: str = "",
    ) -> str:
        """Start a program and return its session id."""
        request = NewRequest(self._id(), label, launcher, cols, rows, token)
        return str(self.ask(request)["session"])

    def ask(self, request: ControlRequest) -> dict[str, object]:
        """Send one control request and return its successful result."""
        with self._client() as client:
            reply = client.request(request)
            assert isinstance(reply, SuccessReply), reply
            return dict(reply.result)

    def request_id(self) -> int:
        """Return an id no other request of this rig has used."""
        return self._id()

    def hand_over_signal(self) -> None:
        """Ask for a hand-over without the command, which needs the state folder."""
        os.kill(self.pid, signal.SIGUSR2)

    @property
    def handed_over(self) -> bool:
        """Whether a new build has started in the daemon's own process."""
        log = self.state / "logs" / "lux.log"
        # A rehearsal has a pid of its own; only ``exec`` starts this one again.
        started = f"terminal daemon started (pid={self.pid},"
        return log.read_text().count(started) > 1

    def wait_logged(self, text: str) -> None:
        log = self.state / "logs" / "lux.log"
        deadline = time.monotonic() + 20
        while text not in log.read_text():
            assert self.running, f"daemon ended before logging {text!r}"
            assert time.monotonic() < deadline, f"never logged {text!r}"
            time.sleep(0.05)

    def listed(self) -> list[dict[str, object]]:
        with self._client() as client:
            reply = client.request(ListRequest(self._id()))
            assert isinstance(reply, SuccessReply), reply
            sessions = reply.result["sessions"]
            assert isinstance(sessions, list)
            return sessions

    def type(self, session: str, text: str) -> None:
        with self._client() as client:
            channel, _ = self._attach(client, session)
            client.send(Frame(channel, FrameKind.DATA, text.encode()))
            client.drain(channel, 0.3)

    def screen(self, session: str, rows: int = 24) -> list[str]:
        """Return the non-blank rows the daemon would show a new viewer."""
        with self._client() as client:
            _, snapshot = self._attach(client, session, rows)
            term = restore_binary(snapshot)
            return [line.rstrip() for line in screen_rows(term) if line.strip()]

    def wait_screen(self, session: str, row: str, rows: int = 24) -> list[str]:
        deadline = time.monotonic() + 10
        while row not in (shown := self.screen(session, rows)):
            assert time.monotonic() < deadline, f"no {row!r} in {shown}"
            time.sleep(0.05)
        return shown

    def _install_supervisor(self) -> None:
        """Register the daemon with a ``systemctl`` of the rig's own."""
        home = Path(self._environment["HOME"])
        assert self.unit.is_relative_to(home)
        self.unit.parent.mkdir(parents=True)
        self.unit.write_text("")
        tools = self._root / "bin"
        tools.mkdir()
        (tools / "systemctl").write_text(
            _SUPERVISOR.format(
                python=sys.executable,
                pids=str(self._supervised),
                log=str(self._root / "supervisor.log"),
                command=[str(self.build), "--socket", str(self.socket)],
            )
        )
        (tools / "systemctl").chmod(0o700)
        # The private daemon is registered here, not in the user's launchd.
        launchctl = tools / "launchctl"
        launchctl.write_text('#!/bin/sh\n[ "$*" = "list com.punt-labs.luxd-pty" ]\n')
        launchctl.chmod(0o700)
        path = self._environment["PATH"]
        self._environment["PATH"] = f"{tools}{os.pathsep}{path}"

    @property
    def _supervised(self) -> Path:
        """Every daemon pid the rig has started, newest last."""
        return self._root / "supervised.json"

    @property
    def supervised_pids(self) -> list[int]:
        return [int(pid) for pid in json.loads(self._supervised.read_text())]

    def wait_restarted(self) -> None:
        """Wait for the daemon the supervisor started to take requests."""
        note = self.state / "pty-owner.json"
        deadline = time.monotonic() + 30
        wanted = self.supervised_pids[-1]
        while not note.exists() or json.loads(note.read_text())["pid"] != wanted:
            assert time.monotonic() < deadline, "the new daemon never listened"
            time.sleep(0.05)

    def close(self) -> None:
        for pid in self.supervised_pids[1:]:
            self._end_supervised(pid)
        if self.state.is_dir():
            self.state.chmod(0o700)  # a test may have made it unwritable
        if self.running:
            self._process.send_signal(signal.SIGTERM)
            self._process.wait(timeout=10)

    @staticmethod
    def _end_supervised(pid: int) -> None:
        """End a daemon the rig's supervisor started, and wait: it writes a log."""
        stat = Path(f"/proc/{pid}/stat")
        with contextlib.suppress(ProcessLookupError, FileNotFoundError):
            os.kill(pid, signal.SIGTERM)
            deadline = time.monotonic() + 10
            while stat.read_text().rsplit(")", 1)[1].split()[0] != "Z":
                assert time.monotonic() < deadline, f"daemon {pid} did not end"
                time.sleep(0.02)

    def _attach(
        self, client: WireClient, session: str, rows: int = 24
    ) -> tuple[int, bytes]:
        # Attaching sizes the program's terminal, so a viewer asks for its rows.
        reply = client.request(AttachRequest(self._id(), session, rows=rows))
        assert isinstance(reply, SuccessReply), reply
        channel, snapshot = client.snapshot(dict(reply.result))
        return channel, snapshot.data

    @contextmanager
    def _client(self) -> Generator[WireClient]:
        client = WireClient(self.socket)
        try:
            hello = HelloRequest(self._id(), WIRE_VERSION, snapshot_version())
            assert isinstance(client.request(hello), SuccessReply)
            yield client
        finally:
            client.close()

    def _id(self) -> int:
        self._next_id += 1
        return self._next_id

    def _wait_listening(self) -> None:
        deadline = time.monotonic() + 30
        note = self.state / "pty-owner.json"
        while not (self.socket.exists() and note.exists()):
            assert self.running, (self._root / "daemon.err").read_text()
            if time.monotonic() >= deadline:
                break  # an owner note that never comes fails the test, not setup
            time.sleep(0.05)


@contextmanager
def handover_rig(
    launchers: str = "", prelude: str = "", *, menu: bool = False
) -> Generator[HandoverRig]:
    with tempfile.TemporaryDirectory(prefix="lxh-", dir="/tmp") as name:
        rig = HandoverRig(Path(name), launchers=launchers, prelude=prelude, menu=menu)
        try:
            yield rig
        finally:
            rig.close()
