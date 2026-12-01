"""SIGTERM ends a Display stuck in native code at once, and the next start recovers."""

from __future__ import annotations

import os
import signal
import socket
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
from punt_lux.display.socket_server import SocketListener

if TYPE_CHECKING:
    from collections.abc import Iterator

# The real entry point runs with the render loop replaced by a stand-in that claims
# the socket through the real listener, then blocks in native code with SIGTERM
# masked on its main thread. That is how a hidden window that macOS has stopped
# waking leaves the main thread: the signal reaches another thread, so no Python
# handler can run. Only the kernel's default action can end such a process.
_STUCK_DISPLAY = """
import ctypes
import signal
import sys
from pathlib import Path

import punt_lux.display.luxd_display as entry
from punt_lux.display.socket_listener_callbacks import SocketListenerCallbacks
from punt_lux.display.socket_server import SocketListener


class StuckLoop:
    def __init__(self, socket_path, test_auto_click=False):
        self._path = Path(socket_path)

    def run(self):
        listener = SocketListener(
            SocketListenerCallbacks(
                on_message=lambda sock, msg: None,
                on_client_disconnected=lambda fd: None,
                on_error=lambda severity, message, context: None,
            )
        )
        assert listener.setup(self._path)
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
        print("ready", flush=True)
        ctypes.CDLL(None).sleep(60)


entry.RenderLoop = StuckLoop
entry.DisplayEntryPoint.serve(sys.argv[1])
"""


@pytest.fixture
def socket_path() -> Iterator[Path]:
    # AF_UNIX paths are short on macOS, so the directory is not under tmp_path.
    with tempfile.TemporaryDirectory(prefix="lux-") as directory:
        yield Path(directory) / "display.sock"


@pytest.fixture
def stuck_display(socket_path: Path, tmp_path: Path) -> Iterator[subprocess.Popen[str]]:
    process = subprocess.Popen(
        [sys.executable, "-c", _STUCK_DISPLAY, str(socket_path)],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env={**os.environ, "HOME": str(tmp_path)},
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "ready"
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


def test_sigterm_ends_a_display_stuck_in_native_code(
    stuck_display: subprocess.Popen[str],
) -> None:
    stuck_display.send_signal(signal.SIGTERM)

    # Death by the signal itself, within the Hub's two-second reap window.
    assert stuck_display.wait(timeout=2) == -signal.SIGTERM


def test_the_next_start_clears_the_socket_the_stopped_display_left(
    stuck_display: subprocess.Popen[str], socket_path: Path
) -> None:
    stuck_display.send_signal(signal.SIGTERM)
    stuck_display.wait(timeout=2)
    assert socket_path.exists()  # killed by the signal, nothing cleaned up

    listener = SocketListener(
        SocketListenerCallbacks(
            on_message=lambda _sock, _msg: None,
            on_client_disconnected=lambda _fd: None,
            on_error=lambda _severity, _message, _context: None,
        )
    )
    try:
        assert listener.setup(socket_path)
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(str(socket_path))
    finally:
        listener.shutdown()
