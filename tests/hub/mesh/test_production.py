"""Real Hub commands and TLS sessions, including two stores on one host."""

from __future__ import annotations

import socket
import subprocess
import sys
from contextlib import ExitStack
from pathlib import Path
from typing import Self

import pytest

from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.settings.rooms_file import RoomsFile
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

    def cli(self, *args: str) -> str:
        result = subprocess.run(
            [str(Path(sys.executable).with_name("lux")), "hub", "mesh", *args],
            env=self._env,
            timeout=30,
            text=True,
            capture_output=True,
            check=False,
        )
        assert result.returncode == 0, result.stderr
        return result.stdout

    def join(self, layout: str = "layout") -> None:
        assert f"on for {layout}" in self.cli(
            "on", "--layout", layout, "--host", "127.0.0.1", "--port", str(self._port)
        )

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
        assert "sharing off" in self.cli("off")
        with socket.socket() as probe:
            assert probe.connect_ex(("127.0.0.1", self._port)) != 0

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
