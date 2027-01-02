"""The same Display replica recovers the shell through a replacement Hub."""

from __future__ import annotations

import errno
import shlex
import time
from collections.abc import Callable, Iterator
from contextlib import ExitStack
from typing import Self, cast
from unittest.mock import Mock

import pytest

pytest.importorskip("pyghostty")
pytest.importorskip("imgui_bundle")

from imgui_bundle import imgui

from punt_lux.display.terminal.painter import Painter
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_sessions import RemoteSessions
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.terminal.output import SessionSnapshot
from punt_lux.terminal.snapshot import snapshot_version
from punt_lux.wire.stream.control import WIRE_VERSION
from punt_lux.wire.stream.control_fields import ControlFields
from punt_lux.wire.stream.frames import Frame, FrameKind
from punt_lux.wire.stream.hello import HelloRequest
from punt_lux.wire.stream.replies import ReplyCodec, SuccessReply
from punt_lux.wire.stream.session_requests import ListRequest
from tests.display.real_imgui_popups import RealImguiPopups
from tests.pty.restart_rig import DaemonProcess, HubProcess, Sandbox, wait_until
from tests.pty.terminal_rig import TerminalRig
from tests.pty.tunnel_display import TunnelDisplay, remember_machine_name
from tests.pty.wire_client import WireClient

pytestmark = pytest.mark.integration

_PEER_LIMIT = 8
_HISTORY = "history-000"
_OFFLINE_RESULT = "offline-output"


class _Restart:
    """Drive a fresh Hub on the same paths without replacing the Display or PTY."""

    sandbox: Sandbox
    daemon: DaemonProcess
    display: TunnelDisplay

    def __new__(
        cls, sandbox: Sandbox, daemon: DaemonProcess, display: TunnelDisplay
    ) -> Self:
        self = super().__new__(cls)
        self.sandbox = sandbox
        self.daemon = daemon
        self.display = display
        return self

    def start_hub(self, cleanup: ExitStack) -> HubProcess:
        remember_machine_name(HubPaths(self.sandbox.home / ".punt-labs" / "lux"))
        hub = HubProcess(
            self.sandbox,
            {
                "LUX_PTY_SOCKET": str(self.sandbox.daemon_socket),
                "LUX_SOCKET": str(self.display.path),
            },
        )
        cleanup.callback(hub.stop)
        hub.wait_listening()
        return hub

    def session_position(self, monitor: WireClient, name: str) -> int:
        reply = monitor.request(ListRequest(2))
        assert isinstance(reply, SuccessReply)
        rows = reply.result["sessions"]
        assert isinstance(rows, list)
        [row] = rows
        assert isinstance(row, dict)
        session = ControlFields(cast("dict[str, object]", row))
        assert session.session() == name
        return session.integer("position", 0, (1 << 63) - 1)

    def assert_peers(self, expected: int) -> None:
        """Prove the exact number of free PeerBook slots by admitting real peers."""
        with ExitStack() as cleanup:
            for _ in range(_PEER_LIMIT - expected):
                self.monitor(cleanup)
            overflow = WireClient(self.sandbox.daemon_socket)
            cleanup.callback(overflow.close)
            try:
                overflow.request(HelloRequest(1, WIRE_VERSION, snapshot_version()))
            except (EOFError, ConnectionResetError, BrokenPipeError):
                return
            except OSError as exc:
                if exc.errno != errno.ENOTCONN:
                    raise
            else:
                pytest.fail("daemon admitted a peer beyond its limit")

    def monitor(self, cleanup: ExitStack) -> WireClient:
        peer = WireClient(self.sandbox.daemon_socket)
        cleanup.callback(peer.close)
        hello = peer.request(HelloRequest(1, WIRE_VERSION, snapshot_version()))
        assert isinstance(hello, SuccessReply)
        return peer


@pytest.fixture
def restart() -> Iterator[_Restart]:
    sandbox = Sandbox()
    with ExitStack() as cleanup:
        cleanup.callback(sandbox.remove)
        daemon = DaemonProcess(sandbox, hostname=None, label="hub-restart", menu=False)
        cleanup.callback(daemon.stop)
        display = TunnelDisplay()
        cleanup.callback(display.close)
        yield _Restart(sandbox, daemon, display)


def test_peer_limit_accepts_only_a_closed_overflow_socket(
    restart: _Restart, monkeypatch: pytest.MonkeyPatch
) -> None:
    # Darwin can report ENOTCONN on send when the daemon closes before hello.
    request = Mock(side_effect=OSError(errno.ENOTCONN, "peer closed"))
    monkeypatch.setattr(WireClient, "request", request)
    restart.assert_peers(_PEER_LIMIT)
    with pytest.raises(OSError, match="peer closed"):
        restart.assert_peers(_PEER_LIMIT - 1)
    request.side_effect = OSError(errno.EIO, "unrelated failure")
    with pytest.raises(OSError, match="unrelated failure"):
        restart.assert_peers(_PEER_LIMIT)
    request.side_effect = None
    with pytest.raises(pytest.fail.Exception, match="beyond its limit"):
        restart.assert_peers(_PEER_LIMIT)


def _pump_until(
    rig: TerminalRig,
    check: Callable[[], bool],
    observe: Callable[[tuple[Frame, ...]], None] = lambda _: None,
) -> None:
    def pump() -> bool:
        rig.pump(observe)
        return check()

    assert wait_until(pump, 15), "Display did not reach the expected terminal state"


def _checkpoint(frames: list[Frame], channel: int) -> SessionSnapshot:
    # The initial snapshot on a new channel starts with the attach reply's
    # metadata. SNAPSHOT_START is the metadata frame on an already open channel.
    metadata = [
        dict(reply.result)
        for frame in frames
        if frame.channel == 0
        and isinstance(reply := ReplyCodec.decode(frame.payload), SuccessReply)
        and reply.result.get("channel") == channel
    ]
    [start] = metadata
    fragments = [frame for frame in frames if frame.channel == channel]
    assert fragments and all(frame.kind is FrameKind.SNAPSHOT for frame in fragments)
    return SessionSnapshot.from_dict(
        start, b"".join(frame.payload for frame in fragments)
    )


def test_hub_restart_reattaches_display_to_full_checkpoint(
    restart: _Restart, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(restart.sandbox.home))
    with ExitStack() as cleanup:
        monitor = restart.monitor(cleanup)
        with ExitStack() as first_hub:
            restart.start_hub(first_hub)
            name = restart.daemon.open_terminal()
            shell_pids = restart.daemon.shell_pids()
            assert len(shell_pids) == 1
            rig = TerminalRig(restart.display)
            cleanup.callback(rig.close)
            replica = rig.get(name)
            _pump_until(rig, lambda: replica.phase is RemotePhase.READY)

            release = restart.sandbox.home / "release-output"
            replica.write(
                (
                    'i=0; while [ "$i" -lt 80 ]; do '
                    "printf 'history-%03d\\n' \"$i\"; i=$((i + 1)); done; "
                    "printf 'armed-%s\\n' now; "
                    f"while [ ! -f {shlex.quote(str(release))} ]; do sleep 0.05; done; "
                    "printf 'offline-%s\\n' output; read -r release\n"
                ).encode()
            )
            _pump_until(rig, lambda: "armed-now" in replica.view.term.text())
            assert _HISTORY not in replica.view.term.text()
            assert _HISTORY in replica.view.term.contents()
            prior_channel = replica.channel
            prior_position = restart.session_position(monitor, name)
            restart.assert_peers(2)

        _pump_until(rig, lambda: replica.phase is RemotePhase.DISCONNECTED)
        assert replica.status.startswith("disconnected:")
        assert replica.channel == 0
        _pump_until(
            rig, lambda: "no terminal connection from the Hub" in replica.status
        )
        restart.assert_peers(1)
        replica.write(b"printf 'unexpected-%s\\n' replay\n")
        release.touch()
        position = prior_position + len((_OFFLINE_RESULT + "\r\n").encode())
        assert wait_until(
            lambda: restart.session_position(monitor, name) == position, 15
        )
        assert _OFFLINE_RESULT not in replica.view.term.contents()

        restart.start_hub(cleanup)
        frames: list[Frame] = []
        _pump_until(rig, lambda: replica.phase is RemotePhase.READY, frames.extend)
        assert rig.get(name) is replica
        assert replica.channel != prior_channel
        snapshot = _checkpoint(frames, replica.channel)
        assert snapshot.is_checkpoint
        assert (snapshot.session, snapshot.position) == (name, position)
        assert restart.daemon.shell_pids() == shell_pids
        restart.assert_peers(2)

        replica.write(
            b"release\nprintf 'resumed-%s\\n' first\nprintf 'resumed-%s\\n' second\n"
        )
        _pump_until(rig, lambda: "resumed-second" in replica.view.term.text())
        contents = replica.view.term.contents()
        assert "unexpected-replay" not in contents
        assert "unexpected-%s" not in contents
        markers = (
            _HISTORY,
            "armed-now",
            _OFFLINE_RESULT,
            "resumed-first",
            "resumed-second",
        )
        assert all(contents.count(marker) == 1 for marker in markers), contents
        assert [contents.index(marker) for marker in markers] == sorted(
            contents.index(marker) for marker in markers
        )


class _Keyboard:
    """Type into the Display's focused terminal, pumping its link every frame."""

    display: RealImguiPopups
    rig: TerminalRig

    def __new__(cls, display: RealImguiPopups, rig: TerminalRig) -> Self:
        self = super().__new__(cls)
        self.display = display
        self.rig = rig
        return self

    def step(self) -> None:
        self.rig.pump()
        self.display.frames(1)
        time.sleep(0.002)

    def type(self, text: str) -> None:
        io = imgui.get_io()
        for char in text:
            if char == "\r":
                io.add_key_event(imgui.Key.enter, True)
                self.step()
                io.add_key_event(imgui.Key.enter, False)
            else:
                io.add_input_character(ord(char))
            self.step()

    def type_until(self, check: Callable[[], bool], line: str) -> int:
        """Type ``line`` over and over until ``check``; return the bytes typed."""
        typed = 0
        deadline = time.monotonic() + 30
        while not check():
            assert time.monotonic() < deadline, "the terminal did not get there"
            self.type(line)
            typed += len(line)
        return typed

    def resume(self) -> None:
        io = imgui.get_io()
        for down in (True, False):
            io.add_key_event(imgui.Key.mod_ctrl, down)
            io.add_key_event(imgui.Key.mod_shift, down)
            io.add_key_event(imgui.Key.space, down)
            for _ in range(4):
                self.step()


def test_typing_across_a_hub_restart_sends_the_shell_no_part_of_a_command(
    restart: _Restart, monkeypatch: pytest.MonkeyPatch
) -> None:
    """What the PTY receives is what was typed before the Hub went, and no more."""
    monkeypatch.setenv("HOME", str(restart.sandbox.home))
    monkeypatch.setattr(Painter, "paint", Mock())
    received = restart.sandbox.home / "received-bytes"
    with ExitStack() as cleanup:
        display = RealImguiPopups(monkeypatch)
        cleanup.callback(display.destroy)
        with ExitStack() as first_hub:
            restart.start_hub(first_hub)
            name = restart.daemon.open_terminal()
            rig = TerminalRig(restart.display)
            cleanup.callback(rig.close)
            monkeypatch.setattr(RemoteSessions, "get", rig.get)
            replica = rig.get(name)
            _pump_until(rig, lambda: replica.phase is RemotePhase.READY)
            record = f"stty raw -echo; exec tee {shlex.quote(str(received))}"
            replica.write(f"exec sh -c {shlex.quote(record)}\r".encode())
            _pump_until(rig, received.exists)
            spec: dict[str, object] = {"kind": "terminal", "id": "t", "session": name}
            display.show_wire("shell", spec)
            keyboard = _Keyboard(display, rig)
            for _ in range(10):
                keyboard.step()
            display.click_in("shell", dx=60, dy=60)
            keyboard.type("before ")
            _pump_until(rig, lambda: received.read_bytes() == b"before ")

        command = "rm -rf scratch\r"
        typed = keyboard.type_until(
            lambda: replica.phase is RemotePhase.DISCONNECTED, command
        )
        for _ in range(4):  # and on while the Hub is down
            keyboard.type(command)
            typed += len(command)
        with ExitStack() as second_hub:
            restart.start_hub(second_hub)
            typed += keyboard.type_until(
                lambda: replica.phase is RemotePhase.READY, command
            )
            for _ in range(8):  # typing goes on well after the screen is back
                keyboard.type(command)
                typed += len(command)
            for _ in range(100):
                keyboard.step()
            got = received.read_bytes()
            print(f"typed {typed} bytes across the restart; PTY received {got!r}")
            assert got == b"before "

            keyboard.resume()
            keyboard.type("fresh\r")
            _pump_until(rig, lambda: received.read_bytes().endswith(b"fresh\r"))
            print(f"after Ctrl+Shift+Space, PTY received {received.read_bytes()!r}")
            assert received.read_bytes() == b"before fresh\r"
