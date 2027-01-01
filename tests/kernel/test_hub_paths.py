"""Tests for the HubPaths class in punt_lux.kernel.hub_paths."""

from __future__ import annotations

import os
import socket
from collections.abc import Generator
from contextlib import contextmanager
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from unittest.mock import patch

import pytest

from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.hub_paths import HubPaths


class TestHubPaths:
    def test_dir_defaults_to_home(self, tmp_path: Path):
        with patch.object(LuxHome, "resolve", return_value=LuxHome(tmp_path)):
            assert HubPaths().dir == tmp_path

    def test_dir_honors_root_override(self, tmp_path: Path):
        assert HubPaths(tmp_path).dir == tmp_path

    def test_pid_path(self, tmp_path: Path):
        assert HubPaths(tmp_path).pid_path == tmp_path / "hub.pid"

    def test_port_path(self, tmp_path: Path):
        assert HubPaths(tmp_path).port_path == tmp_path / "hub.port"


class TestReadPort:
    def test_returns_none_when_missing(self, tmp_path: Path):
        assert HubPaths(tmp_path).read_port() is None

    def test_reads_valid_port(self, tmp_path: Path):
        (tmp_path / "hub.port").write_text("8430\n")
        assert HubPaths(tmp_path).read_port() == 8430

    def test_returns_none_on_invalid(self, tmp_path: Path):
        (tmp_path / "hub.port").write_text("not_a_number")
        assert HubPaths(tmp_path).read_port() is None


class TestIsRunning:
    def test_returns_false_when_no_pid(self, tmp_path: Path):
        assert HubPaths(tmp_path).is_running() is False

    def test_returns_false_on_dead_pid(self, tmp_path: Path):
        (tmp_path / "hub.pid").write_text("999999999")
        assert HubPaths(tmp_path).is_running() is False

    def test_returns_true_for_current_process(self, tmp_path: Path):
        (tmp_path / "hub.pid").write_text(str(os.getpid()))
        assert HubPaths(tmp_path).is_running() is True

    def test_returns_false_on_corrupt_pid(self, tmp_path: Path):
        (tmp_path / "hub.pid").write_text("garbage")
        assert HubPaths(tmp_path).is_running() is False

    def test_non_positive_pid_is_not_running(self, tmp_path: Path):
        """A corrupt PID file of '0' or '-1' reads as not running, never signalled."""
        pid_file = tmp_path / "hub.pid"
        paths = HubPaths(tmp_path)
        for corrupt in ("0", "-1"):
            pid_file.write_text(corrupt)
            with patch("punt_lux.kernel.hub_paths.os.kill") as kill:
                assert paths.is_running() is False
            kill.assert_not_called()


_HUB_HEALTH = b'{"status": "ok", "sessions": 0}'


@contextmanager
def _answering(body: bytes) -> Generator[int]:
    """Serve ``body`` to every GET on a loopback port, and yield the port."""

    class _Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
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


def _published(root: Path, port: int, pid: int) -> HubPaths:
    paths = HubPaths(root)
    paths.port_path.write_text(str(port))
    paths.pid_path.write_text(str(pid))
    return paths


class TestOtherHub:
    def test_a_live_pid_whose_port_answers_as_a_hub_is_one(self, tmp_path: Path):
        with _answering(_HUB_HEALTH) as port:
            paths = _published(tmp_path, port, os.getpid())
            assert paths.other_hub(1) == (os.getpid(), port)

    def test_a_live_pid_with_nothing_on_the_port_is_not(self, tmp_path: Path):
        """A crashed Hub leaves no socket, even when its PID has been reused."""
        with socket.socket() as unused:
            unused.bind(("127.0.0.1", 0))
            port = unused.getsockname()[1]
        # A bound socket that never listened can time out on macOS.
        paths = _published(tmp_path, port, os.getppid())
        assert paths.other_hub(1) is None

    def test_a_connect_timeout_preserves_the_published_hub(self, tmp_path: Path):
        paths = _published(tmp_path, 49433, os.getppid())
        with patch("socket.create_connection", side_effect=TimeoutError) as dial:
            assert paths.other_hub(1) == (os.getppid(), 49433)
        assert dial.call_args.args[0] == ("127.0.0.1", 49433)

    @pytest.mark.parametrize("body", [b"hello", b"[]", b'{"status": "ok"}'])
    def test_a_port_another_program_took_is_not(self, tmp_path: Path, body: bytes):
        with _answering(body) as port:
            paths = _published(tmp_path, port, os.getppid())
            assert paths.other_hub(1) is None

    def test_a_dead_pid_is_not(self, tmp_path: Path):
        with _answering(_HUB_HEALTH) as port:
            assert _published(tmp_path, port, 999999999).other_hub(1) is None

    def test_the_callers_own_port_is_not(self, tmp_path: Path):
        with _answering(_HUB_HEALTH) as port:
            paths = _published(tmp_path, port, os.getpid())
            assert paths.other_hub(port) is None

    def test_a_number_that_is_no_port_is_not(self, tmp_path: Path):
        paths = _published(tmp_path, 10**20, os.getpid())
        assert paths.other_hub(1) is None

    def test_nothing_published_is_not(self, tmp_path: Path):
        assert HubPaths(tmp_path).other_hub(1) is None
