"""Program output wakes the daemon loop; descriptors it will not read do not."""

from __future__ import annotations

import shlex
import sys
import tempfile
import time
from collections.abc import Callable, Iterator
from functools import partial
from pathlib import Path
from typing import Self
from unittest.mock import patch

import pytest

pytest.importorskip("pyghostty")

from punt_lux.pty.core import SessionCore
from punt_lux.pty.holder import PtyHolder
from punt_lux.pty.program_watch import ProgramWatch
from punt_lux.pty.server import PtyServer
from punt_lux.pty.session import TerminalSession
from punt_lux.pty.session_name import SessionName
from punt_lux.pty.session_spec import SessionSpec
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.attach import AttachRequest
from punt_lux.wire.stream.control import WIRE_VERSION, ControlCodec, ControlRequest
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import ReplyCodec, SuccessReply
from tests.pty.fake_process import FakeProcess
from tests.pty.launchers import CommandFactory
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration

TICK_TIMEOUT_S = 10.0
OUTPUT_DELAY_S = 0.5


class WakeRig:
    """A server driven by hand from the test thread, with one attached viewer."""

    _server: PtyServer
    _client: WireClient
    _channel: int

    def __new__(cls, code: str, directory: Path) -> Self:
        self = super().__new__(cls)
        path = directory / "pty.sock"
        command = shlex.join([sys.executable, "-u", "-c", code])
        core = partial(SessionCore, CommandFactory(command))
        with patch("punt_lux.pty.server.SessionCore", core):
            self._server = PtyServer(path, idle_timeout=None)
        self._client = WireClient(path)
        self.settle()
        self._request(HelloRequest(1, WIRE_VERSION, snapshot_version()))
        created = self._request(NewRequest(2, "wake", "", 80, 24))
        attached = self._request(AttachRequest(3, str(created.result["session"])))
        self._channel, _ = self._client.snapshot(dict(attached.result))
        return self

    def settle(self) -> None:
        for _ in range(3):
            self._server.tick(0.02)

    def ticks(self, count: int, timeout: float) -> float:
        """Run ``count`` ticks of ``timeout``; return the elapsed seconds."""
        start = time.monotonic()
        for _ in range(count):
            self._server.tick(timeout)
        return time.monotonic() - start

    def ticks_until_seen(self, text: bytes, timeout: float) -> float:
        """Tick until the viewer has received ``text``; return time spent in ticks.

        A handful of ticks suffice: one wakes for the output, one flushes it.
        """
        seen = bytearray()
        spent = 0.0
        for _ in range(6):
            spent += self.ticks(1, timeout)
            frames = self._client.drain(self._channel, 0.05)
            for frame in frames:
                if frame.kind is FrameKind.DATA:
                    seen.extend(frame.payload)
            if text in seen:
                return spent
        pytest.fail(f"viewer never received {text!r}; got {bytes(seen)!r}")

    def close(self) -> None:
        self._client.close()
        self._server.close()

    def _request(self, request: ControlRequest) -> SuccessReply:
        self._client.send(Frame(0, FrameKind.DATA, ControlCodec.encode(request)))
        self.settle()
        reply = self._client.next(0)
        assert reply.kind is FrameKind.DATA
        decoded = ReplyCodec.decode(reply.payload)
        assert isinstance(decoded, SuccessReply)
        return decoded


@pytest.fixture
def rig() -> Iterator[Callable[[str], WakeRig]]:
    made: list[WakeRig] = []

    def make(code: str) -> WakeRig:
        wake = WakeRig(code, Path(tempfile.mkdtemp(prefix="lux-")))
        made.append(wake)
        return wake

    yield make
    for each in made:
        each.close()


def test_program_output_wakes_the_loop_before_the_timeout(
    rig: Callable[[str], WakeRig],
) -> None:
    code = (
        f"import time; time.sleep({OUTPUT_DELAY_S}); "
        "print('LATE', flush=True); time.sleep(30)"
    )
    wake = rig(code)
    spent = wake.ticks_until_seen(b"LATE", TICK_TIMEOUT_S)
    # Without the wake, the tick that spans the output sleeps its whole timeout.
    assert spent < TICK_TIMEOUT_S / 2, f"ticks spent {spent:.2f}s waiting for output"


def test_an_exited_program_does_not_make_the_loop_return_at_once(
    rig: Callable[[str], WakeRig],
) -> None:
    wake = rig("import time; time.sleep(0.2); print('bye', flush=True)")
    wake.ticks_until_seen(b"[process exited]", TICK_TIMEOUT_S)
    timeout = 0.3
    assert wake.ticks(1, timeout) >= timeout * 0.9


def test_a_holder_offers_its_master_only_while_it_will_be_read() -> None:
    holder = PtyHolder(["true"])
    try:
        assert len(holder.wake_descriptors()) == 1
        deadline = time.monotonic() + 4
        while holder.alive and time.monotonic() < deadline:
            holder.pump()
        assert holder.wake_descriptors() == ()
    finally:
        deadline = time.monotonic() + 4
        while not holder.close() and time.monotonic() < deadline:
            time.sleep(0.01)
    assert holder.wake_descriptors() == ()


def test_a_session_that_is_not_running_offers_no_descriptors() -> None:
    process = FakeProcess(descriptors=(7,))
    session = TerminalSession(
        SessionSpec("t1", NewRequest(1, "one")),
        process,
        ProgramWatch(process, SessionName.given("one")),
    )
    assert session.wake_descriptors() == (7,)
    session.close()
    assert session.wake_descriptors() == ()
