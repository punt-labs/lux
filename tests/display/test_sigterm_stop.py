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

from punt_lux.display.connection.socket_binder import SocketBinder
from punt_lux.service.display_paths import DisplayPaths

if TYPE_CHECKING:
    from collections.abc import Iterator

# The real entry point runs with the display process replaced by a stand-in that
# claims the socket through the real binder, then blocks in native code with SIGTERM
# masked on its main thread. That is how a hidden window that macOS has stopped
# waking leaves the main thread: the signal reaches another thread, so no Python
# handler can run. Only the kernel's default action can end such a process. The
# stand-in starts a thread of its own to receive the signal, so the result does not
# depend on any background thread that telemetry or logging may start.
_STUCK_DISPLAY = """
import ctypes
import signal
import sys
import threading
import time
from pathlib import Path

import punt_lux.display.luxd_display as entry
from punt_lux.display.connection.socket_binder import SocketBinder
from punt_lux.service.display_paths import DisplayPaths


class StuckProcess:
    def __init__(self, socket_path, test_auto_click=False):
        self._path = Path(socket_path)

    def run(self):
        listener = SocketBinder(DisplayPaths(self._path)).bind()
        assert listener is not None
        threading.Thread(target=time.sleep, args=(60,)).start()
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM, signal.SIGHUP})
        print("ready", flush=True)
        ctypes.CDLL(None).sleep(60)


entry.DisplayProcess = StuckProcess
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
        env={
            **os.environ,
            "HOME": str(tmp_path),
            "LUX_TELEMETRY": "off",
            "PUNT_TELEMETRY": "off",
        },
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "ready"
        yield process
    finally:
        if process.poll() is None:
            process.kill()
        process.wait(timeout=10)


@pytest.mark.parametrize("number", [signal.SIGTERM, signal.SIGHUP])
def test_a_terminating_signal_ends_a_display_stuck_in_native_code(
    stuck_display: subprocess.Popen[str], number: signal.Signals
) -> None:
    stuck_display.send_signal(number)

    # Without the fix a Display stuck in native code never dies, so what is asserted
    # is death by the signal itself; the generous timeout only ends a hung wait.
    assert stuck_display.wait(timeout=30) == -number


def test_the_display_log_says_that_the_signals_keep_their_default_action(
    stuck_display: subprocess.Popen[str], tmp_path: Path
) -> None:
    log = (tmp_path / ".punt-labs/lux/logs/lux.log").read_text()

    assert "SIGTERM and SIGHUP keep their default action" in log


def test_the_next_start_clears_the_socket_the_stopped_display_left(
    stuck_display: subprocess.Popen[str], socket_path: Path
) -> None:
    stuck_display.send_signal(signal.SIGTERM)
    stuck_display.wait(timeout=30)
    assert socket_path.exists()  # killed by the signal, nothing cleaned up

    listener = SocketBinder(DisplayPaths(socket_path)).bind()
    try:
        assert listener is not None
        with socket.socket(socket.AF_UNIX, socket.SOCK_STREAM) as client:
            client.connect(str(socket_path))
    finally:
        if listener is not None:
            listener.close()
