"""Run the Hub byte pipe against the real terminal daemon and REST surface."""

from __future__ import annotations

import json
import os
import shlex
import struct
import subprocess
import sys
import tempfile
import threading
import time
from collections import deque
from contextlib import contextmanager, suppress
from pathlib import Path
from statistics import median
from typing import TYPE_CHECKING, Self

import httpx
import pytest

from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.terminal.connection import TerminalConnection
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.terminal.transfer import SnapshotTransfer
from punt_lux.wire.model import PingMessage, PongMessage
from punt_lux.wire.stream.attach import AttachRequest
from punt_lux.wire.stream.control import WIRE_VERSION, ControlCodec, ControlRequest
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.new_request import NewRequest
from punt_lux.wire.stream.replies import ReplyCodec, SuccessReply
from punt_lux.wire.stream.session_requests import KillRequest
from tests.live_luxd import until
from tests.pty.conftest import running_daemon
from tests.pty.launchers import LauncherTable
from tests.pty.tunnel_display import TunnelDisplay, remember_machine_name
from tests.wire.model.display_double import Peer

if TYPE_CHECKING:
    import socket
    from collections.abc import Callable, Generator


# Bytes a second a viewer must receive for the terminal to count as flooding.
_FLOOD_RATE = 256 * 1024


class _ProbeDisplay(TunnelDisplay):
    """Keep the placement's Display connection responsive during sustained writes."""

    _readers: list[threading.Thread]
    _stopping: threading.Event

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._readers = []
        self._stopping = threading.Event()
        return self

    def _greet(self, sock: socket.socket) -> None:
        super()._greet(sock)
        if sock in self._held:
            reader = threading.Thread(target=self._answer, args=(Peer(sock),))
            self._readers.append(reader)
            reader.start()

    def _answer(self, peer: Peer) -> None:
        while not self._stopping.is_set():
            frames = peer.read_numbered(timeout=0.25)
            if not frames and self._is_closed(peer.raw):
                return
            for seq, message in frames:
                peer.accept(seq)
                if isinstance(message, PingMessage):
                    peer.send(PongMessage(ts=message.ts))

    def close(self) -> None:
        self._stopping.set()
        try:
            for reader in self._readers:
                reader.join(timeout=5)
                assert not reader.is_alive()
        finally:
            super().close()


@contextmanager
def running_hub(
    upstream: Path,
    *,
    placed_probe: bool = False,
) -> Generator[tuple[HubPaths, subprocess.Popen[bytes], TunnelDisplay]]:
    """Run an isolated Hub between its own Display and a terminal daemon socket."""
    with tempfile.TemporaryDirectory(prefix="lux-hub-", dir="/tmp") as directory:
        home = Path(directory)
        paths = HubPaths(home / ".punt-labs" / "lux")
        display = _ProbeDisplay() if placed_probe else TunnelDisplay()
        remember_machine_name(paths)
        env = {
            **os.environ,
            "HOME": directory,
            "LUX_PTY_SOCKET": str(upstream),
            "LUX_SOCKET": str(display.path),
        }
        command = [
            sys.executable,
            "-c",
            "from punt_lux.hub.luxd import main; main()",
            "--port",
            "0",
        ]
        if placed_probe:
            command[1:3] = ["-m", "tests.pty.placed_probe"]
        with subprocess.Popen(command, env=env) as hub:
            try:
                until(lambda: paths.port_path.exists() or hub.poll() is not None)
                assert hub.poll() is None
                yield paths, hub, display
            finally:
                if hub.poll() is None:
                    hub.terminate()
                    try:
                        hub.wait(timeout=15)
                    except subprocess.TimeoutExpired:
                        hub.kill()
                        hub.wait(timeout=5)
                        raise
                display.close()


class _Viewer:
    _connection: TerminalConnection
    _frames: deque[Frame]
    _source: Path | TunnelDisplay

    def __new__(cls, source: Path | TunnelDisplay) -> Self:
        """Reach the daemon straight, or through the next stream a Hub dialled."""
        self = super().__new__(cls)
        self._connection = (
            TerminalConnection(source)
            if isinstance(source, Path)
            else TerminalConnection.adopt(source.take())
        )
        self._frames = deque()
        self._source = source
        return self

    def close(self) -> None:
        self._connection.close()

    def hello(self) -> None:
        self.request(HelloRequest(1, WIRE_VERSION, snapshot_version()))

    def send(self, channel: int, kind: FrameKind, data: bytes) -> None:
        self._connection.queue(Frame(channel, kind, data))

    def request(self, request: ControlRequest) -> dict[str, object]:
        self.send(0, FrameKind.DATA, ControlCodec.encode(request))
        while True:
            frame = self.receive()
            if frame.channel == 0:
                reply = ReplyCodec.decode(frame.payload)
                assert isinstance(reply, SuccessReply), reply
                assert reply.request_id == request.request_id
                return dict(reply.result)

    def receive(self) -> Frame:
        deadline = time.monotonic() + 5
        while not self._frames:
            assert time.monotonic() < deadline, f"no terminal frame from {self._source}"
            self._frames.extend(self._connection.pump())
            if not self._frames:
                time.sleep(0.001)
        frame = self._frames.popleft()
        self._credit(frame)
        return frame

    def flood_sample(self, channel: int) -> int:
        frames = [*self._frames, *self._connection.pump()]
        self._frames.clear()
        for frame in frames:
            self._credit(frame)
        return sum(
            len(frame.payload)
            for frame in frames
            if frame.channel == channel and frame.kind is FrameKind.DATA
        )

    def snapshot(self, session: str, metadata: dict[str, object]) -> str:
        snapshot = SnapshotTransfer(session)
        snapshot.begin(metadata)
        while True:
            frame = self.receive()
            assert (frame.channel, frame.kind) == (snapshot.channel, FrameKind.SNAPSHOT)
            if terminal := snapshot.feed(frame.payload):
                return terminal.text()

    def output(self, channel: int, through: bytes) -> bytes:
        output = bytearray()
        deadline = time.monotonic() + 5
        while through not in output:
            assert time.monotonic() < deadline, bytes(output)
            frame = self.receive()
            assert (frame.channel, frame.kind) == (channel, FrameKind.DATA)
            output.extend(frame.payload)
        return bytes(output)

    def _credit(self, frame: Frame) -> None:
        if frame.channel and frame.kind in (FrameKind.DATA, FrameKind.SNAPSHOT):
            self.send(
                frame.channel, FrameKind.CREDIT, struct.pack("<I", len(frame.payload))
            )


def _program(daemon: Path, code: str) -> str:
    table = LauncherTable(daemon.parent.parent / "launchers.json")
    return table.register(shlex.join([sys.executable, "-u", "-c", code]))


@pytest.mark.integration
def test_terminal_protocol_is_ordered_and_not_duplicated(daemon: Path) -> None:
    label = _program(
        daemon,
        "import os, tty\n"
        "tty.setraw(0)\n"
        "print('READY', flush=True)\n"
        "while byte := os.read(0, 1):\n"
        "    print(byte.hex(), flush=True)\n",
    )
    with running_hub(daemon) as (_, _, display):
        viewer = _Viewer(display)
        try:
            viewer.hello()
            session = str(viewer.request(NewRequest(2, label))["session"])
            metadata = viewer.request(AttachRequest(3, session))
            channel = metadata["channel"]
            assert isinstance(channel, int)
            if "READY" not in viewer.snapshot(session, metadata):
                viewer.output(channel, b"READY\n")

            viewer.send(channel, FrameKind.RESIZE, struct.pack("<HH", 100, 30))
            start = viewer.receive()
            assert (start.channel, start.kind) == (channel, FrameKind.SNAPSHOT_START)
            resized = json.loads(start.payload)
            assert (resized["cols"], resized["rows"]) == (100, 30)
            assert "READY" in viewer.snapshot(session, resized)

            for byte in b"abc":
                viewer.send(channel, FrameKind.DATA, bytes([byte]))
            # The raw PTY program, not Display key handling or canonical echo,
            # emits exactly one hex line per received input byte.
            assert viewer.output(channel, b"63\n") == b"61\n62\n63\n"
            viewer.send(channel, FrameKind.DATA, b"d")
            assert viewer.output(channel, b"64\n") == b"64\n"
            viewer.request(KillRequest(4, session))
        finally:
            viewer.close()


def _fd_count(pid: int) -> int:
    """Count what ``pid`` holds open, except the lock each log line takes briefly."""
    held = 0
    for entry in Path(f"/proc/{pid}/fd").iterdir():
        with suppress(FileNotFoundError):  # closed since it was listed
            held += not entry.readlink().name.endswith(".rotate.lock")
    return held


@pytest.mark.integration
def test_each_leg_closes_and_reclaims_resources() -> None:
    with tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as directory:
        root = Path(directory)
        upstream = root / "private" / "pty.sock"
        with running_hub(upstream) as (_, hub, display):
            # At most, not equal: a fresh Hub can hold one short-lived socket here.
            baseline = _fd_count(hub.pid) if sys.platform == "linux" else 0
            viewers: list[_Viewer] = []
            try:
                with running_daemon(root) as daemon:
                    assert daemon == upstream
                    for _ in range(12):
                        viewer = _Viewer(display)
                        try:
                            viewer.hello()
                        finally:
                            viewer.close()
                    # The churn leaves the tunnel able to serve the next viewer.
                    viewer = _Viewer(display)
                    viewers.append(viewer)
                    viewer.hello()
                for viewer in viewers:
                    with pytest.raises(EOFError):
                        viewer.receive()
            finally:
                for viewer in viewers:
                    viewer.close()
            if baseline:
                # The one spare the tunnel holds is the only socket left over.
                until(lambda: _fd_count(hub.pid) <= baseline + 1, timeout=10)


def test_balanced_flood_samples_preserve_limits() -> None:
    calls: list[str] = []

    def sample(label: str) -> tuple[list[float], float]:
        calls.append(label)
        # A load change between the first and second halves affects both paths.
        return [0.010 if len(calls) <= 4 else 0.030] * 80, 256 * 1024

    assert _balanced_flood(sample) == (20, 20, 256 * 1024, 256 * 1024)
    assert calls == ["direct", "relayed", "relayed", "direct"] * 2


@pytest.mark.parametrize("delay", [0.0, 0.010])
def test_flood_distinguishes_one_busy_window_from_sustained_cost(delay: float) -> None:
    windows = iter([0.010, 0.060, 0.010, 0.010, 0.010, 0.010, 0.010, 0.010])

    def sample(label: str) -> tuple[list[float], float]:
        duration = next(windows) + (delay if label == "relayed" else 0)
        if duration >= 0.060:
            return [duration] * 80, 256 * 1024
        return [0.001] * 75 + [duration] * 5, 256 * 1024

    direct, relayed, _, _ = _balanced_flood(sample)
    assert direct == 10
    assert relayed == (10 + delay * 1000)


def _balanced_flood(
    sample: Callable[[str], tuple[list[float], float]],
) -> tuple[float, float, float, float]:
    # Each path runs first and last equally often. Compare median window p95s,
    # not a pooled p95 dominated by a single busy interval on one path.
    direct: list[float] = []
    relayed: list[float] = []
    direct_rates: list[float] = []
    relay_rates: list[float] = []
    for label in ("direct", "relayed", "relayed", "direct") * 2:
        times, rate = sample(label)
        assert len(times) == 80
        p95 = sorted(times)[75] * 1000
        if label == "direct":
            direct.append(p95)
            direct_rates.append(rate)
        else:
            relayed.append(p95)
            relay_rates.append(rate)
    return (
        median(direct),
        median(relayed),
        min(direct_rates),
        min(relay_rates),
    )


@contextmanager
def _flooded(
    path: Path | TunnelDisplay, session: str
) -> Generator[tuple[_Viewer, int]]:
    """Attach a viewer to a flooding terminal, once its output has begun."""
    viewer = _Viewer(path)
    try:
        viewer.hello()
        metadata = viewer.request(AttachRequest(2, session))
        channel = metadata["channel"]
        assert isinstance(channel, int)
        viewer.snapshot(session, metadata)
        deadline = time.monotonic() + 5
        while viewer.flood_sample(channel) == 0:
            assert time.monotonic() < deadline, "terminal flood did not reach viewer"
        yield viewer, channel
    finally:
        viewer.close()


def _write_scene(http: httpx.Client, label: str) -> float:
    start = time.monotonic()
    response = http.put(f"/scenes/{label}", json={"scene_id": label, "elements": []})
    took = time.monotonic() - start
    assert response.status_code == 200, response.text
    return took


def _scene_sample(
    http: httpx.Client, path: Path | TunnelDisplay, session: str, label: str
) -> tuple[list[float], float]:
    times = []
    received = 0
    with _flooded(path, session) as (viewer, channel):
        start = time.monotonic()
        for _ in range(80):
            times.append(_write_scene(http, label))
            received += viewer.flood_sample(channel)
        # A rate, not a total: quicker writes leave less time for output.
        return times, received / (time.monotonic() - start)


@contextmanager
def _flood(
    daemon: Path,
) -> Generator[tuple[httpx.Client, dict[str, Path | TunnelDisplay], str]]:
    label = _program(
        daemon,
        "import os\n"
        "line = b'x' * 4095 + bytes([10])\n"
        "while True:\n"
        "    os.write(1, line)\n",
    )
    with running_hub(daemon, placed_probe=True) as (paths, _, display):
        relay = _Viewer(display)
        try:
            relay.hello()
            session = str(relay.request(NewRequest(2, label))["session"])
            port = paths.read_port()
            assert port is not None
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                headers={
                    "X-Lux-Client-Kind": "cli",
                    "X-Lux-Client-Name": "relay-probe",
                },
                trust_env=False,
            ) as http:
                relay.close()
                yield http, {"direct": daemon, "relayed": display}, session
            relay = _Viewer(display)
            relay.hello()
            relay.request(KillRequest(3, session))
        finally:
            relay.close()


@pytest.mark.integration
def test_output_flood_delivers_traffic_on_both_paths(daemon: Path) -> None:
    with _flood(daemon) as (http, paths, session):
        for label, path in paths.items():
            received = 0
            with _flooded(path, session) as (viewer, channel):
                deadline = time.monotonic() + 30
                while received < 256 * 1024:
                    assert time.monotonic() < deadline, (label, received)
                    _write_scene(http, label)
                    received += viewer.flood_sample(channel)


@pytest.mark.slow
def test_output_flood_keeps_rest_scene_latency_near_direct_baseline(
    daemon: Path, record_property: Callable[[str, object], None]
) -> None:
    with _flood(daemon) as (http, paths, session):

        def sample(label: str) -> tuple[list[float], float]:
            return _scene_sample(http, paths[label], session, label)

        direct, relayed, direct_rate, relay_rate = _balanced_flood(sample)
    record_property("direct_p95_ms", round(direct, 2))
    record_property("relay_p95_ms", round(relayed, 2))
    record_property("direct_bytes_per_s", round(direct_rate))
    record_property("relay_bytes_per_s", round(relay_rate))
    assert min(direct_rate, relay_rate) >= _FLOOD_RATE
    assert relayed <= min(direct + 5, 50), (direct, relayed)
