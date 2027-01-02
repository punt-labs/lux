"""Exercise Hub telemetry teardown against the daemon process."""

from __future__ import annotations

import asyncio
import logging
import os
import signal
import socket
import sqlite3
import stat
import subprocess
import sys
import tempfile
import threading
import time
from contextlib import closing
from pathlib import Path
from typing import TYPE_CHECKING
from unittest.mock import MagicMock

import httpx
import pytest
from fastapi import FastAPI

from punt_lux.applets.claim import SessionClaim
from punt_lux.hub.handshake_connector import HandshakeConnector
from punt_lux.hub.hub_lifespan import HubLifespan
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.wire.model import (
    ConnectMessage,
    ReadyMessage,
    recv_message,
    send_message,
)
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.machine_name import MachineName
from punt_lux.wire.model.messages.wire_vocabulary import CLIENT_VOCABULARY
from tests.placed_terminal import ORIGIN

if TYPE_CHECKING:
    from collections.abc import Generator


@pytest.fixture
def short_root() -> Generator[Path]:
    """Yield a directory whose socket paths fit the 104 bytes macOS allows."""
    with tempfile.TemporaryDirectory(prefix="lxhub-", dir="/tmp") as directory:
        yield Path(directory)


@pytest.mark.parametrize(
    ("namespace_mode", "claim_first"),
    [
        pytest.param(None, False, id="fresh"),
        pytest.param(0o775, True, id="legacy-claim-first"),
        pytest.param(0o775, False, id="legacy-hub-first"),
        pytest.param(0o660, False, id="nonsearchable-namespace"),
    ],
)
def test_hub_and_claim_share_a_private_root(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    namespace_mode: int | None,
    claim_first: bool,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = HubPaths()
    previous_umask = os.umask(0o002)
    try:
        if namespace_mode is not None:
            paths.dir.mkdir(parents=True)
            assert stat.S_IMODE(paths.dir.parent.stat().st_mode) == 0o775
            assert stat.S_IMODE(paths.dir.stat().st_mode) == 0o775
            paths.dir.parent.chmod(namespace_mode)
        if claim_first:
            assert SessionClaim.for_session("lux-notes", 4321).take()
        assert HubLifespan(paths).record_listening(8430) == os.getpid()
        assert paths.read_port() == 8430
        assert stat.S_IMODE(paths.dir.parent.stat().st_mode) == 0o700
        assert stat.S_IMODE(paths.dir.stat().st_mode) == 0o700
        assert SessionClaim.for_session("lux-notes", 4321).take()
        assert stat.S_IMODE((paths.dir / "sessions").stat().st_mode) == 0o700
    finally:
        os.umask(previous_umask)


def test_hub_and_claim_use_an_owned_namespace_symlink_target(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = HubPaths()
    link = paths.dir.parent
    target = tmp_path / "relocated"
    target.mkdir()
    target.chmod(0o775)
    link.symlink_to(target, target_is_directory=True)
    root = target / "lux"

    assert HubLifespan(paths).record_listening(8430) == os.getpid()
    assert (root / "hub.port").read_text() == "8430"
    assert SessionClaim.for_session("lux-notes", 4321).take()
    assert (root / "sessions" / "lux-notes-4321.pid").is_file()
    assert stat.S_IMODE(target.stat().st_mode) == 0o700


@pytest.mark.parametrize("link_namespace", [False, True], ids=["local", "relocated"])
@pytest.mark.parametrize("hub_first", [True, False], ids=["hub", "claim"])
@pytest.mark.parametrize("namespace_mode", [0o700, 0o775], ids=["private", "writable"])
def test_hub_and_claim_reject_a_symlink_below_the_namespace(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    *,
    link_namespace: bool,
    hub_first: bool,
    namespace_mode: int,
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    paths = HubPaths()
    namespace = paths.dir.parent
    if link_namespace:
        namespace = tmp_path / "relocated"
        paths.dir.parent.symlink_to(namespace, target_is_directory=True)
    namespace.mkdir()
    namespace.chmod(namespace_mode)
    target = tmp_path / "unrelated"
    target.mkdir()
    target.chmod(0o755)
    paths.dir.symlink_to(target, target_is_directory=True)

    with pytest.raises(PermissionError, match="not an owned directory"):
        if hub_first:
            HubLifespan(paths).record_listening(8430)
        else:
            SessionClaim.for_session("lux-notes", 4321)

    assert stat.S_IMODE(namespace.stat().st_mode) == 0o700
    with pytest.raises(PermissionError, match="not an owned directory"):
        SessionClaim.for_session("lux-notes", 4321)
    assert stat.S_IMODE(target.stat().st_mode) == 0o755
    assert not list(target.iterdir())


class TestNameLookupAtStart:
    @pytest.fixture(autouse=True)
    def no_peripherals(self, monkeypatch: pytest.MonkeyPatch) -> None:
        monkeypatch.setattr("punt_lux.hub.hub_lifespan.peripherals", MagicMock())

    def test_a_connect_during_the_lookup_waits_for_it(
        self, short_root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        calls: list[threading.Thread] = []
        entered, release = threading.Event(), threading.Event()

        def slow_fqdn() -> str:
            calls.append(threading.current_thread())
            entered.set()
            release.wait(5.0)
            return "okinos.example"

        monkeypatch.setattr(socket, "getfqdn", slow_fqdn)
        client, display = socket.socketpair()
        connector = HandshakeConnector(name="lux", kind="hub")

        def connect() -> None:
            connector.resolve_identity()
            connector.complete_handshake(client, "test", 5.0)

        async def start_and_connect() -> None:
            async with HubLifespan(HubPaths(short_root / "lux")).run(FastAPI()):
                assert await asyncio.to_thread(entered.wait, 5.0)
                dial = threading.Thread(target=connect)
                send_message(display, ReadyMessage())
                dial.start()
                dial.join(0.1)
                assert dial.is_alive()  # waiting, with no temporary name sent
                release.set()
                dial.join(5.0)

        with client, display:
            asyncio.run(start_and_connect())
            message = recv_message(display, CLIENT_VOCABULARY, timeout=1)

        assert isinstance(message, ConnectMessage)
        assert message.hub_id == HubId("okinos.example", os.getpid()).wire_token
        assert len(calls) == 1

    def test_the_hub_starts_and_stops_without_waiting_for_the_lookup(
        self, short_root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        threads: list[threading.Thread] = []
        entered, release = threading.Event(), threading.Event()

        def stuck_fqdn() -> str:
            threads.append(threading.current_thread())
            entered.set()
            release.wait(5.0)
            return "okinos.example"

        monkeypatch.setattr(socket, "getfqdn", stuck_fqdn)

        async def start_and_stop() -> None:
            async with HubLifespan(HubPaths(short_root / "lux")).run(FastAPI()):
                assert await asyncio.to_thread(entered.wait, 5.0)

        asyncio.run(start_and_stop())
        (lookup,) = threads
        still_looking, daemon = lookup.is_alive(), lookup.daemon
        release.set()
        lookup.join(5.0)

        assert (still_looking, daemon) == (True, True)  # nor will process exit

    def test_a_restarted_hub_declares_the_remembered_name_without_waiting(
        self, short_root: Path, monkeypatch: pytest.MonkeyPatch
    ) -> None:
        paths = HubPaths(short_root / "lux")
        monkeypatch.setattr(socket, "getfqdn", lambda: "okinos.example")

        async def run_until_looked_up() -> None:
            async with HubLifespan(paths).run(FastAPI()):
                for thread in threading.enumerate():
                    if thread.name == "hub-machine-name":
                        await asyncio.to_thread(thread.join, 5.0)

        asyncio.run(run_until_looked_up())
        MachineName.forget()  # the next Hub is a new process
        release = threading.Event()

        def stuck_fqdn() -> str:
            release.wait(5.0)
            return "okinos.moved.example"

        monkeypatch.setattr(socket, "getfqdn", stuck_fqdn)

        async def declare_while_looking() -> str:
            async with HubLifespan(paths).run(FastAPI()):
                declared = HubId.current().hostname
                assert not release.is_set()
                release.set()
                for thread in threading.enumerate():
                    if thread.name == "hub-machine-name":
                        await asyncio.to_thread(thread.join, 5.0)
                assert HubId.current().hostname == declared
                return declared

        assert asyncio.run(declare_while_looking()) == "okinos.example"
        assert "okinos.moved.example" in (paths.dir / "machine-name").read_text()

    def test_a_failed_lookup_is_logged_and_the_hub_starts(
        self,
        short_root: Path,
        monkeypatch: pytest.MonkeyPatch,
        caplog: pytest.LogCaptureFixture,
    ) -> None:
        failed = threading.Event()

        def fail() -> str:
            failed.set()
            raise OSError("no hostname")

        monkeypatch.setattr(socket, "getfqdn", fail)

        async def start_and_stop() -> None:
            async with HubLifespan(HubPaths(short_root / "lux")).run(FastAPI()):
                assert await asyncio.to_thread(failed.wait, 5.0)
                for thread in threading.enumerate():
                    if thread.name == "hub-machine-name":
                        thread.join(5.0)

        with caplog.at_level(logging.ERROR, logger="punt_lux.hub.hub_lifespan"):
            asyncio.run(start_and_stop())

        assert "machine name lookup failed" in caplog.text


def test_competing_hub_does_not_remove_live_hub_metadata(
    short_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.hub.hub_lifespan.peripherals", MagicMock())
    monkeypatch.setattr(socket, "getfqdn", lambda: "okinos.example")
    paths = HubPaths(short_root / "lux")
    app = FastAPI()

    async def run_competing_hub() -> None:
        first = HubLifespan(paths)
        async with first.run(app):
            port = 8430
            pid = first.record_listening(port)

            competitor = HubLifespan(HubPaths(paths.dir))
            async with competitor.run(app):
                pass  # it stops without ever having listened

            assert paths.read_port() == port
            assert paths.pid_file.recorded_pid() == pid
            assert paths.is_running()

        assert not paths.port_path.exists()
        assert not paths.pid_path.exists()
        for thread in threading.enumerate():
            if thread.name == "hub-machine-name":
                await asyncio.to_thread(thread.join, 5.0)

    asyncio.run(run_competing_hub())


def test_failed_pid_publication_retires_partial_metadata(short_root: Path) -> None:
    paths = HubPaths(short_root / "lux")
    paths.prepare()
    paths.pid_path.mkdir()
    with pytest.raises(IsADirectoryError):
        HubLifespan(paths).record_listening(8430)
    assert not paths.port_path.exists()
    assert not (paths.dir / "pty.key").exists()


def test_shutdown_preserves_new_port_for_same_pid(short_root: Path) -> None:
    paths = HubPaths(short_root / "lux")
    first = HubLifespan(paths)
    pid = first.record_listening(40001)
    HubLifespan(paths).record_listening(8430)
    first._remove_runtime_files()
    assert paths.pid_file.recorded_pid() == pid
    assert paths.read_port() == 8430
    assert (paths.dir / "pty.key").exists()


@pytest.mark.integration
def test_shutdown_preserves_successor_on_same_port(
    short_root: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HOME", str(short_root))
    monkeypatch.setenv("LUX_TELEMETRY", "off")
    monkeypatch.setattr("punt_lux.hub.hub_lifespan.peripherals", MagicMock())
    monkeypatch.setattr(socket, "getfqdn", lambda: "isolated.example")
    paths = HubPaths()
    assert paths.dir.is_relative_to(short_root)
    key = paths.dir / "pty.key"
    port = 40001

    async def handover() -> None:
        first = HubLifespan(paths)
        async with first.run(FastAPI()):
            pid = first.record_listening(port)
            original = key.read_bytes()
            # Publish from a distinct process with its own maintenance key.
            successor = await asyncio.create_subprocess_exec(
                sys.executable,
                "-c",
                "from punt_lux.hub.hub_lifespan import HubLifespan\n"
                "from punt_lux.kernel.hub_paths import HubPaths\n"
                f"HubLifespan(HubPaths()).record_listening({port})",
            )
            try:
                assert await asyncio.wait_for(successor.wait(), timeout=20) == 0
            finally:
                if successor.returncode is None:
                    successor.kill()
                    await successor.wait()
            assert successor.pid != pid
            assert paths.pid_file.recorded_pid() == successor.pid
            replacement = key.read_bytes()
            assert replacement != original
        assert paths.read_port() == port
        assert paths.pid_file.recorded_pid() == successor.pid
        assert key.read_bytes() == replacement

    asyncio.run(handover())


@pytest.mark.integration
def test_hub_flushes_render_metrics_on_sigterm(short_root: Path) -> None:
    state = short_root / ".punt-labs" / "lux"
    paths = HubPaths(state)
    env = {
        **os.environ,
        "HOME": str(short_root),
        "PUNT_TELEMETRY": "on",
        "LUX_TELEMETRY": "on",
        "PUNT_TELEMETRY_EXPORTER": "sqlite",
    }
    command = [
        sys.executable,
        str(Path(__file__).resolve().parents[1] / "placed_terminal.py"),
        "--port",
        "0",
    ]
    with subprocess.Popen(command, cwd=short_root, env=env) as hub:
        try:
            deadline = time.monotonic() + 20
            port = paths.read_port()
            while port is None and hub.poll() is None and time.monotonic() < deadline:
                time.sleep(0.02)
                port = paths.read_port()
            assert port is not None, f"Hub did not bind (exit={hub.poll()})"
            response = httpx.put(
                f"http://127.0.0.1:{port}/scenes/flush-test",
                json={"scene_id": "flush-test", "elements": []},
                headers={
                    "X-Lux-Client-Kind": "cli",
                    "X-Lux-Client-Name": "test",
                    **ORIGIN.to_headers(),
                },
                timeout=5,
                trust_env=False,
            )
            assert response.status_code == 200
            shown = response.json()
            assert (shown["kind"], shown["scene_id"]) == ("ok", "flush-test")
            assert shown["frame_generation"]["serial"] == 1
            assert shown["frame_generation"]["boot"]
            with closing(sqlite3.connect(state / "telemetry.db")) as db:
                before_shutdown = db.execute("SELECT count(*) FROM metric_points")
                assert before_shutdown.fetchone() == (0,)
            hub.terminate()
            assert hub.wait(timeout=20) == -signal.SIGTERM
        finally:
            if hub.poll() is None:
                hub.kill()
                hub.wait()

    with closing(sqlite3.connect(state / "telemetry.db")) as db:
        assert db.execute("SELECT name, count FROM metric_points").fetchall() == [
            ("lux.hub.operation_duration", 1)
        ]
