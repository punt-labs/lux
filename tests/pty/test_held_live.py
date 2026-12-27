"""A held session on a real daemon, seen as the Display and the helper see it."""

from __future__ import annotations

import asyncio
import shlex
import struct
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Self

import pytest

pytest.importorskip("pyghostty")

from punt_lux.client.end_server import EndServer
from punt_lux.pty.daemon_exchange import DaemonExchange
from punt_lux.pty.launcher import Launcher
from punt_lux.pty.menu_listener import TerminalMenu
from punt_lux.pty.terminal_ends import TerminalEnds
from punt_lux.pty.window_remover import WindowRemover
from punt_lux.terminal.output import SessionSnapshot
from punt_lux.terminal.snapshot import restore_binary, snapshot_version
from punt_lux.wire.stream.attach import AttachRequest
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import SuccessReply
from punt_lux.wire.stream.session_requests import ListRequest
from tests.pty.stub_hub import StubHub
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration


class Viewer:
    """One Display connection to one launcher session on the daemon."""

    _client: WireClient
    _channel: int
    _session: str
    _snapshot: SessionSnapshot

    def __new__(cls, socket: Path, session: str) -> Self:
        self = super().__new__(cls)
        self._client, self._session = cls._hello(socket), session
        reply = self._client.request(AttachRequest(3, session))
        assert isinstance(reply, SuccessReply), reply
        self._channel, self._snapshot = self._client.snapshot(dict(reply.result))
        return self

    @classmethod
    def launch(cls, socket: Path) -> str:
        """Start the launcher named ``Tool`` and return its session id."""
        client = cls._hello(socket)
        try:
            reply = client.request(NewRequest(2, "", launcher="Tool"))
            assert isinstance(reply, SuccessReply), reply
            return str(reply.result["session"])
        finally:
            client.close()

    @staticmethod
    def _hello(socket: Path) -> WireClient:
        client = WireClient(socket)
        hello = HelloRequest(1, WIRE_VERSION, snapshot_version())
        assert isinstance(client.request(hello), SuccessReply)
        return client

    @property
    def size(self) -> tuple[int, int]:
        return self._snapshot.cols, self._snapshot.rows

    def read_until(self, text: bytes) -> bytes:
        """Read what the daemon pushes, asking it nothing, until ``text`` shows."""
        seen = bytearray()
        deadline = time.monotonic() + 8
        if text.decode() in restore_binary(self._snapshot.data).text():
            return text
        while text not in seen:
            assert time.monotonic() < deadline, f"no {text!r} in {bytes(seen)!r}"
            frame = self._client.next(self._channel)
            if frame.kind is FrameKind.DATA:
                seen.extend(frame.payload)
        return bytes(seen)

    def send(self, kind: FrameKind, payload: bytes) -> None:
        self._client.send(Frame(self._channel, kind, payload))

    def close(self) -> None:
        self._client.close()


def _state(socket: Path, session: str) -> str:
    """Return the session's state in ``list``, or ``gone``."""
    reply = DaemonExchange(socket).ask(ListRequest(2))
    rows = reply.result["sessions"]
    assert isinstance(rows, list)
    states = {str(r["session"]): str(r.get("state", "gone")) for r in rows}
    return states.get(session, "gone")


def _wait(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 8
    while not check():
        assert time.monotonic() < deadline, "condition not reached"
        time.sleep(0.05)


async def _until(check: Callable[[], bool]) -> None:
    deadline = time.monotonic() + 8
    while not check():
        assert time.monotonic() < deadline, "condition not reached"
        await asyncio.sleep(0.05)


@pytest.fixture
def configure(terminals_file: Path) -> Iterator[Callable[..., None]]:
    """List one launcher named ``Tool`` for the daemon."""

    def write(command: str, cwd: str = "") -> None:
        terminals_file.write_text(Launcher("Tool", command, cwd).to_toml())

    yield write


@pytest.mark.parametrize(
    ("ending", "notice"),
    [
        ("exit 3", b"[process exited: status 3]"),
        (
            "exec "
            + shlex.join(
                [
                    sys.executable,
                    "-c",
                    "import os,time; os.closerange(0,256); time.sleep(30)",
                ]
            ),
            b"[process exited]",
        ),
    ],
    ids=["exited", "closed-its-terminal"],
)
def test_an_idle_daemon_notices_the_ending_unasked(
    daemon: Path,
    configure: Callable[..., None],
    ending: str,
    notice: bytes,
) -> None:
    configure(f"sleep 0.5; {ending}")
    viewer = Viewer(daemon, Viewer.launch(daemon))
    try:
        viewer.read_until(notice)
    finally:
        viewer.close()


def test_a_display_that_restarts_attaches_to_a_held_session_and_resizes_it(
    daemon: Path, configure: Callable[..., None]
) -> None:
    configure("lazzygit-not-installed")
    session = Viewer.launch(daemon)
    _wait(lambda: _state(daemon, session) == "held")
    first = Viewer(daemon, session)
    first.read_until(b"[process exited: status 127]")
    first.close()

    again = Viewer(daemon, session)
    try:
        again.send(FrameKind.RESIZE, struct.pack("<HH", 100, 30))
        other = Viewer(daemon, session)  # a later viewer follows the session's size
        assert other.size == (100, 30)
        other.close()
    finally:
        again.close()


def test_a_missing_directory_is_held_and_says_so(
    daemon: Path, configure: Callable[..., None], tmp_path: Path
) -> None:
    configure("true", cwd=str(tmp_path / "gone"))
    session = Viewer.launch(daemon)
    viewer = Viewer(daemon, session)
    try:
        viewer.read_until(b"[process exited: status 127]")
        assert _state(daemon, session) == "held"
    finally:
        viewer.close()


@pytest.mark.parametrize(
    ("status", "state"), [(0, "gone"), (1, "held")], ids=["exit-0", "exit-1"]
)
def test_a_launcher_that_ends_at_once_keeps_its_frame_only_when_it_fails(
    daemon: Path, configure: Callable[..., None], status: int, state: str
) -> None:
    configure(f"exit {status}")
    session = Viewer.launch(daemon)

    _wait(lambda: _state(daemon, session) not in ("running", "exited"))

    assert _state(daemon, session) == state


def test_ctrl_c_on_tail_within_five_seconds_closes_the_frame(
    daemon: Path, configure: Callable[..., None], tmp_path: Path
) -> None:
    log = tmp_path / "log"
    log.write_text("following\n")
    configure(f"tail -f {log}")
    session = Viewer.launch(daemon)
    viewer = Viewer(daemon, session)
    try:
        viewer.read_until(b"following")
        viewer.send(FrameKind.DATA, b"\x03")
        _wait(lambda: _state(daemon, session) == "gone")
    finally:
        viewer.close()


def test_the_helper_shows_a_held_frame_on_connect_and_its_close_button_ends_it(
    daemon: Path, configure: Callable[..., None]
) -> None:
    configure("lazzygit-not-installed")
    session = Viewer.launch(daemon)
    _wait(lambda: _state(daemon, session) == "held")
    frame = f"terminal-{session}"
    hub = StubHub(EndServer(TerminalEnds(DaemonExchange(daemon), WindowRemover()).end))
    menu = TerminalMenu(hub.clients, DaemonExchange(daemon))

    async def scenario() -> None:
        task = asyncio.create_task(menu.serve())
        try:
            await _until(lambda: frame in hub.scenes)
            await hub.press_close(frame)
            await _until(lambda: frame not in hub.scenes)
        finally:
            task.cancel()

    asyncio.run(scenario())
    assert _state(daemon, session) == "gone"
