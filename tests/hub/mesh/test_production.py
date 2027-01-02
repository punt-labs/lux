"""Real Hub commands and TLS sessions, including two stores on one host."""

from __future__ import annotations

import socket
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Self
from unittest.mock import Mock

import pytest

from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
from punt_lux.hub.room_board import RoomBoard
from tests.display._mtls_harness import MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.pty.restart_rig import HubProcess, Sandbox, wait_until


def _port() -> int:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        return int(probe.getsockname()[1])


class Node:
    _box: Sandbox
    _env: dict[str, str]
    _port: int
    _layout: str

    def __new__(
        cls, box: Sandbox, name: str, material: MtlsMaterial, display: int
    ) -> Self:
        self = super().__new__(cls)
        self._box = box
        self._port = _port()
        (box.home / "sitecustomize.py").write_text(
            f"import socket\nsocket.getfqdn = lambda name='': name or {name!r}\n"
        )
        anchor = box.home / "ca.pem"
        anchor.write_bytes(material.ca.certificate_pem())
        cert, key = material.write_pair(*material.ca.issue_leaf(name))
        self._env = {
            **box.environment(),
            "PYTHONPATH": str(box.home),
            "XDG_RUNTIME_DIR": str(box.home),
            "LUX_PTY_SOCKET": str(box.daemon_socket),
            "LUX_DISPLAY_TLS_CA": str(anchor),
            "LUX_DISPLAY_TLS_HOST": "localhost",
            "LUX_DISPLAY_TLS_PORT": str(display),
            "LUX_DISPLAY_TLS_CERT": str(cert),
            "LUX_DISPLAY_TLS_KEY": str(key),
            "DISPLAY": ":197",
        }
        return self

    def start(self, stack: ExitStack) -> None:
        process = HubProcess(self._box, self._env)
        stack.callback(process.stop)
        process.wait_listening()

    def _run(self, *args: str) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [str(Path(sys.executable).with_name("lux")), "hub", "mesh", *args],
            env=self._env,
            timeout=30,
            text=True,
            capture_output=True,
            check=False,
        )

    def cli(self, *args: str) -> str:
        result = self._run(*args)
        assert result.returncode == 0, result.stderr
        return result.stdout

    def join(self, layout: str = "layout") -> None:
        assert f"on for {layout}" in self.cli(
            "on", "--layout", layout, "--host", "127.0.0.1", "--port", str(self._port)
        )
        self._layout = layout

    def status(self) -> str:
        directory = self._box.home / ".punt-labs" / "lux"
        for path in directory.glob("mesh-*.sock"):
            try:
                with socket.socket(socket.AF_UNIX) as stream:
                    stream.settimeout(3)
                    stream.connect(str(path))
                    stream.sendall(b'{"action":"status"}\n')
                    return stream.recv(4096).decode()
            except ConnectionRefusedError:
                continue
        return ""

    def expect(self, count: int) -> None:
        expected = f"{count} authenticated links, {count} presence snapshots"
        assert wait_until(lambda: expected in self.status(), 20), self.status()

    def leave(self) -> None:
        result = self._run("off")
        if result.returncode == 0:
            assert "sharing off" in result.stdout
        else:
            assert result.returncode == 1 and not result.stdout, result
            assert result.stderr == (
                "Warning: Room sharing off. Board coverage may be stale. "
                "Retrying automatically.\n"
            )
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", self._port)) != 0
        board = RoomBoard(self._box.home / ".punt-labs" / "lux" / "room-board.db")

        def withdrawn() -> bool:
            if not self.status().startswith(
                "Room sharing off. 0 authenticated links, 0 presence snapshots."
            ):
                return False
            report = board.coverage.report(self._layout)
            return report.status == "local-only" and not report.peers

        assert wait_until(withdrawn, 20), (
            self.status(),
            board.coverage.report(self._layout),
        )

    def rotate(self, material: MtlsMaterial, name: str) -> None:
        key_path = Path(self._env["LUX_DISPLAY_TLS_KEY"])
        key_path.chmod(0o644)
        self.expect(0)
        key, leaf = material.ca.issue_leaf(name)
        leaf.save(Path(self._env["LUX_DISPLAY_TLS_CERT"]))
        key.save(key_path)
        self.expect(2)

    def change_trust(self) -> None:
        anchor = Path(self._env["LUX_DISPLAY_TLS_CA"])
        original = anchor.read_bytes()
        anchor.write_bytes(MtlsMaterial(self._box.home).ca.certificate_pem())
        self.expect(0)
        anchor.write_bytes(original)
        self.expect(2)


def _expect_pairs(nodes: list[Node]) -> None:
    for node in nodes:
        node.expect(len(nodes) - 1)


def test_leave_waits_for_coverage_after_durable_warning(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    box = Sandbox()
    try:
        node = Node(box, "a.example", MtlsMaterial(tmp_path), _port())
        board = RoomBoard(box.home / ".punt-labs" / "lux" / "room-board.db")
        board.coverage.expect("blue", ("b" * 32,))
        warning = (
            "Warning: Room sharing off. Board coverage may be stale. "
            "Retrying automatically.\n"
        )
        run = Mock(return_value=subprocess.CompletedProcess([], 0, "on for blue", ""))
        monkeypatch.setattr(subprocess, "run", run)
        node.join("blue")
        for code, error in (
            (1, "restart may restore\n"),
            (2, warning),
            (1, warning + "extra"),
        ):
            run.return_value = subprocess.CompletedProcess([], code, "", error)
            with pytest.raises(AssertionError):
                node.leave()
        run.return_value = subprocess.CompletedProcess([], 1, "", warning)
        with pytest.raises(AssertionError):
            node.cli("status")
        checks = 0

        def status(_node: Node) -> str:
            nonlocal checks
            checks += 1
            if checks == 1:
                return "Room sharing off. 1 authenticated links, 1 presence snapshots."
            if checks == 3:
                board.coverage.expect("blue", ())
            return "Room sharing off. 0 authenticated links, 0 presence snapshots."

        monkeypatch.setattr(Node, "status", status)
        node.leave()
        assert checks >= 3
        assert board.coverage.report("blue").status == "local-only"
    finally:
        box.remove()


@pytest.mark.integration
def test_three_processes(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    RoomsFile.at_home().write({"layout_id": "layout"})
    material = MtlsMaterial(tmp_path)
    context = material.ca.trust_anchor().build_ssl_context()
    context.load_cert_chain(*material.write_pair(*material.ca.issue_leaf("localhost")))
    port = _port()

    def display() -> ServedDisplay[PeerHandler]:
        listener = CrossHostListener(context)
        listener.setup("127.0.0.1", port)
        return ServedDisplay(PeerHandler.standard(DisplayLog()), cross_host=listener)

    with ExitStack() as homes:
        nodes: list[Node] = []
        for name in ("same.example", "same.example", "third.example"):
            box = Sandbox()
            homes.callback(box.remove)
            nodes.append(Node(box, name, material, port))
        with ExitStack() as first:
            with display():
                for node in nodes:
                    node.start(first)
                    node.join()
                _expect_pairs(nodes)
            assert "2 authenticated links" in nodes[0].cli("status")
        with ExitStack() as restarted:
            for node in nodes:
                node.start(restarted)
            _expect_pairs(nodes)
            nodes[1].rotate(material, "same.example")
            nodes[2].change_trust()
            nodes[0].leave()
            _expect_pairs(nodes[1:])
            nodes[0].join()
            assert "awaiting introductions" in nodes[0].status()
            with display():
                _expect_pairs(nodes)
                nodes[0].leave()
                _expect_pairs(nodes[1:])
                nodes[0].join()
                _expect_pairs(nodes)
