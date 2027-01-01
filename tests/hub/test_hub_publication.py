"""Which Hub's port and pid files stand when two run under one home."""

from __future__ import annotations

import logging
import os
import socket
import tempfile
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

import pytest

from punt_lux.hub.hub_lifespan import HubLifespan
from punt_lux.kernel.hub_paths import HubPaths

# Stands in for 8430, which belongs to the installed Hub. Nothing binds it.
_DEFAULT_PORT = 40001


@pytest.fixture
def paths(monkeypatch: pytest.MonkeyPatch) -> Generator[HubPaths]:
    monkeypatch.setattr("punt_lux.kernel.hub_paths.DEFAULT_HUB_PORT", _DEFAULT_PORT)
    with tempfile.TemporaryDirectory(prefix="lxpub-", dir="/tmp") as directory:
        yield HubPaths(Path(directory) / "lux")


@contextmanager
def _running_hub() -> Generator[int]:
    """Answer ``/health`` as a Hub does, and yield the port."""

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            body = b'{"status": "ok", "sessions": 0}'
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

    with ThreadingHTTPServer(("127.0.0.1", 0), _Handler) as server:
        thread = Thread(target=server.serve_forever)
        thread.start()
        try:
            yield server.server_port
        finally:
            server.shutdown()
            thread.join()


def _published(paths: HubPaths, port: int, pid: int) -> None:
    paths.prepare()
    paths.port_path.write_text(str(port))
    paths.pid_path.write_text(str(pid))


def test_only_the_publishing_hub_replaces_and_retires_the_key(paths: HubPaths) -> None:
    key = paths.dir / "pty.key"
    with _running_hub() as port:
        _published(paths, port, os.getppid())
        key.write_text("original")
        secondary = HubLifespan(paths)
        secondary.record_listening(port + 1)
        secondary._remove_runtime_files()
        assert key.read_text() == "original"
        owner = HubLifespan(paths)
        owner.record_listening(_DEFAULT_PORT)
        assert key.read_text() != "original"
        assert key.stat().st_mode & 0o777 == 0o600
        owner._remove_runtime_files()
        assert not key.exists()


def test_the_hub_on_the_default_port_publishes_over_another(paths: HubPaths) -> None:
    with _running_hub() as port:
        _published(paths, port, os.getppid())
        HubLifespan(paths).record_listening(_DEFAULT_PORT)
    assert paths.read_port() == _DEFAULT_PORT


def test_a_displaced_hub_stops_without_removing_the_default_hubs_files(
    paths: HubPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    with _running_hub() as port:
        displaced = HubLifespan(paths)
        displaced.record_listening(port)
        default_pid = os.getppid()
        with monkeypatch.context() as other_process:
            other_process.setattr(os, "getpid", lambda: default_pid)
            HubLifespan(paths).record_listening(_DEFAULT_PORT)
        displaced._remove_runtime_files()
    assert paths.read_port() == _DEFAULT_PORT
    assert paths.pid_file.recorded_pid() == default_pid
    assert (paths.dir / "pty.key").exists()


def test_a_hub_too_busy_to_answer_keeps_its_files(
    paths: HubPaths, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("punt_lux.kernel.hub_paths._PROBE_TIMEOUT_S", 0.2)
    with socket.socket() as busy:
        busy.bind(("127.0.0.1", 0))
        busy.listen()  # takes the connection and never answers
        port = busy.getsockname()[1]
        _published(paths, port, os.getppid())
        HubLifespan(paths).record_listening(port + 1)
        assert paths.read_port() == port


def test_the_warning_names_the_other_hub_and_the_cure(
    paths: HubPaths, caplog: pytest.LogCaptureFixture
) -> None:
    with _running_hub() as port, caplog.at_level(logging.WARNING):
        _published(paths, port, os.getppid())
        HubLifespan(paths).record_listening(port + 1)
    (warning,) = [r.getMessage() for r in caplog.records if r.levelno >= 30]
    assert f"pid {os.getppid()}, port {port}" in warning
    assert "stop that one and restart this one" in warning
