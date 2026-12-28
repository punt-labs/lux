"""Exercise both Hub routes through one headless Display and two real PTYs."""

from __future__ import annotations

import os
import socket
import ssl
import subprocess
import sys
import tempfile
from collections.abc import Callable, Generator
from contextlib import ExitStack, contextmanager
from pathlib import Path
from typing import Self

import httpx
import pytest

from punt_lux.display.connection.arrivals import SceneArrived
from punt_lux.display.connection.link_arrivals import HubTerminalArrival
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.display.cross_host_listener import CrossHostListener
from punt_lux.display.display_log import DisplayLog
from punt_lux.display.handoff import Handoff
from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.remote_phase import RemotePhase
from punt_lux.display.terminal.remote_pools import RemotePools
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model import TextElement
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.hub_scoped_key import HubScopedKey
from punt_lux.wire.model.machine_name import RememberedName
from tests.display._mtls_harness import MtlsMaterial
from tests.display.connection.connection_harness import ServedDisplay
from tests.live_luxd import until
from tests.pty.conftest import running_daemon
from tests.pty.launchers import Launch, LauncherTable
from tests.pty.resume_chord import ResumeChord
from tests.pty.running_display import RunningDisplay

pytestmark = pytest.mark.integration

_LOCAL = "local-hub.example.test"
_REMOTE = "remote-hub.example.test"


class _Display:
    _handoff: Handoff
    pools: RemotePools
    scenes: set[tuple[HubId, str]]

    def __new__(
        cls,
        server: ServedDisplay[PeerHandler],
        log: DisplayLog,
        pauses: InputPauses,
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = Handoff(server.thread.inbox, server.thread.outbox, log)
        self.pools = RemotePools(self._handoff, pauses)
        self.pools.wear("dark")
        self.scenes = set()
        return self

    def pump_until(self, predicate: Callable[[], bool]) -> None:
        def reached() -> bool:
            for arrival in self._handoff.drain():
                if isinstance(arrival, HubTerminalArrival):
                    self.pools.apply(arrival)
                elif isinstance(arrival, SceneArrived):
                    self.scenes.update(
                        (arrival.hub, element.content)
                        for element in arrival.scene.elements
                        if isinstance(element, TextElement)
                    )
            self.pools.pump_frame()
            return predicate()

        until(reached)


@contextmanager
def _display(
    path: Path, listener: CrossHostListener, port: int, pauses: InputPauses
) -> Generator[_Display]:
    listener.setup("127.0.0.1", port)
    log = DisplayLog()
    try:
        with ServedDisplay(PeerHandler.standard(log), cross_host=listener) as server:
            path.symlink_to(server.path)
            display = _Display(server, log, pauses)
            try:
                yield display
            finally:
                display.pools.close()
                path.unlink()
    finally:
        listener.shutdown()


@contextmanager
def _hub(
    daemon: Path, display: Path, hostname: str, *tls_args: str
) -> Generator[tuple[HubId, httpx.Client]]:
    home = daemon.parent.parent / "hub-home"
    home.mkdir(mode=0o700, exist_ok=True)
    paths = HubPaths(home / ".punt-labs" / "lux")
    paths.prepare()
    RememberedName(paths.dir / "machine-name").write(socket.gethostname(), hostname)
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("LUX_DISPLAY_TLS_")},
        "HOME": str(home),
        "LUX_PTY_SOCKET": str(daemon),
        "LUX_SOCKET": str(home / "no-local-display.sock" if tls_args else display),
    }
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            "from punt_lux.hub.luxd import main; main()",
            "--port",
            "0",
            *tls_args,
        ],
        env=env,
    ) as process:
        try:
            until(lambda: paths.port_path.exists() or process.poll() is not None)
            port = paths.read_port()
            assert process.poll() is None and port is not None
            with httpx.Client(
                base_url=f"http://127.0.0.1:{port}",
                headers={
                    "X-Lux-Client-Kind": "cli",
                    "X-Lux-Client-Name": "direct-link",
                },
                trust_env=False,
            ) as http:
                yield HubId(hostname, process.pid), http
        finally:
            if process.poll() is None:
                process.terminate()
                try:
                    process.wait(timeout=15)
                except subprocess.TimeoutExpired:
                    process.kill()
                    process.wait(timeout=5)
                    raise


def _publish(http: httpx.Client, scene: str) -> None:
    response = http.put(
        f"/scenes/{scene}",
        json={
            "scene_id": scene,
            "elements": [{"kind": "text", "id": "marker", "content": scene}],
        },
    )
    assert response.status_code == 200, response.text


def _shell(daemon: Path) -> str:
    table = LauncherTable(daemon.parent.parent / "launchers.json")
    return Launch(daemon, table).session("/bin/sh -i")


def _tls(directory: Path, port: int) -> tuple[CrossHostListener, tuple[str, ...]]:
    material = MtlsMaterial(directory)
    anchor = material.ca.trust_anchor()
    ca = directory / "ca.pem"
    ca.write_bytes(anchor.bundle_pem())
    server_cert, server_key = material.write_pair(*material.issue("localhost"))
    context = anchor.build_ssl_context(ssl.Purpose.CLIENT_AUTH)
    context.load_cert_chain(server_cert, server_key)
    cert, key = material.write_pair(*material.issue(_REMOTE))
    return CrossHostListener(context), (
        "--display-tls-host",
        "localhost",
        "--display-tls-port",
        str(port),
        "--display-tls-ca",
        str(ca),
        "--display-tls-cert",
        str(cert),
        "--display-tls-key",
        str(key),
    )


def test_direct_mtls_two_hub_shells_keep_routing_and_recover(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    listener, tls_args = _tls(tmp_path, port)
    with (
        tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as local_root,
        tempfile.TemporaryDirectory(prefix="lxpty-", dir="/tmp") as remote_root,
        running_daemon(Path(local_root)) as local_daemon,
        running_daemon(Path(remote_root)) as remote_daemon,
    ):
        path = Path(local_root) / "display.sock"
        local_session, remote_session = _shell(local_daemon), _shell(remote_daemon)
        with _hub(local_daemon, path, _LOCAL) as (local, local_http):
            local_key = HubScopedKey(local, local_session)
            with ExitStack() as displays:
                first = displays.enter_context(
                    _display(path, listener, port, RunningDisplay.pauses())
                )
                here = first.pools.get(local_key)
                with _hub(remote_daemon, path, _REMOTE, *tls_args) as (remote, http):
                    there = first.pools.get(HubScopedKey(remote, remote_session))
                    first.pump_until(
                        lambda: here.phase is there.phase is RemotePhase.READY
                    )
                    here.write(b"mark=local; echo on-$mark\r")
                    there.write(b"mark=remote; echo on-$mark\r")
                    first.pump_until(
                        lambda: (
                            "on-local" in here.view.term.text()
                            and "on-remote" in there.view.term.text()
                        )
                    )
                    assert "on-remote" not in here.view.term.text()
                    assert "on-local" not in there.view.term.text()

                    there.write(b"yes remote-flood\r")
                    first.pump_until(
                        lambda: there.view.term.text().count("remote-flood") > 2
                    )
                    _publish(http, "during-flood")
                    _publish(local_http, "local-during-flood")
                    here.write(b"echo still-$mark\r")
                    first.pump_until(
                        lambda: (
                            {(remote, "during-flood"), (local, "local-during-flood")}
                            <= first.scenes
                            and "still-local" in here.view.term.text()
                        )
                    )
                    there.write(b"\x03")
                    there.write(b"echo checkpoint-$mark\r")
                    first.pump_until(
                        lambda: "checkpoint-remote" in there.view.term.text()
                    )

                here.write(b"echo hub-down-$mark\r")
                first.pump_until(lambda: "hub-down-local" in here.view.term.text())
                with _hub(remote_daemon, path, _REMOTE, *tls_args) as (restarted, http):
                    remote_key = HubScopedKey(restarted, remote_session)
                    recovered = first.pools.get(remote_key)
                    first.pump_until(lambda: recovered.phase is RemotePhase.READY)
                    assert "checkpoint-remote" in recovered.view.term.text()
                    recovered.write(b"echo hub-back-$mark\r")
                    first.pump_until(
                        lambda: "hub-back-remote" in recovered.view.term.text()
                    )
                    _publish(http, "hub-back")
                    first.pump_until(lambda: (restarted, "hub-back") in first.scenes)
                    displays.close()
                    with _display(path, listener, port, InputPauses()) as second:
                        _assert_restarted_display(
                            second, local_key, remote_key, monkeypatch
                        )


def _assert_restarted_display(
    display: _Display,
    local: HubScopedKey,
    remote: HubScopedKey,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    here, there = display.pools.get(local), display.pools.get(remote)
    display.pump_until(lambda: here.phase is there.phase is RemotePhase.READY)
    assert "hub-down-local" in here.view.term.text()
    assert "hub-back-remote" in there.view.term.text()
    ResumeChord.press(monkeypatch, there)
    ResumeChord.press(monkeypatch, here)
    there.write(b"exit\r")
    display.pump_until(lambda: there.phase is RemotePhase.EXITED)
    here.write(b"echo after-exit-$mark\r")
    display.pump_until(lambda: "after-exit-local" in here.view.term.text())
    assert here.phase is RemotePhase.READY
