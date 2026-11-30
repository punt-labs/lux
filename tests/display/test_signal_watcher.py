"""A Display whose main thread is stuck in native code still stops on SIGTERM."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from pathlib import Path

# The main thread blocks in a native sleep with SIGTERM masked, as an idle render
# loop that macOS has stopped repainting is stuck in native code: the signal
# reaches another thread and no Python handler can run on the main thread.
_STUCK_DISPLAY = """
import ctypes
import signal
from unittest.mock import MagicMock

import functools

import punt_lux.display.exit_signal as exit_module
from punt_lux.display.exit_signal import ExitSignal
from punt_lux.display.exit_deadline import ExitDeadline

# A short grace keeps the probe fast.
exit_module.ExitDeadline = functools.partial(ExitDeadline, grace_s=0.3)
from punt_lux.kernel.logging_config import process_diagnostics

with process_diagnostics("daemon", "probe display"):
    runner = MagicMock()
    runner.app_shall_exit = False
    ExitSignal(runner)
    signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    print("ready", flush=True)
    ctypes.CDLL(None).sleep(30)
"""


def test_a_display_stuck_in_native_code_logs_sigterm_and_exits(tmp_path: Path) -> None:
    process = subprocess.Popen(
        [sys.executable, "-c", _STUCK_DISPLAY],
        stdout=subprocess.PIPE,
        stderr=subprocess.DEVNULL,
        text=True,
        env={**os.environ, "HOME": str(tmp_path), "LUX_LOG_LEVEL": "INFO"},
    )
    try:
        assert process.stdout is not None
        assert process.stdout.readline().strip() == "ready"
        process.send_signal(signal.SIGTERM)
        code = process.wait(timeout=10)
    finally:
        if process.poll() is None:
            process.kill()
            process.wait(timeout=10)

    log = (tmp_path / ".punt-labs/lux/logs/lux.log").read_text()
    assert code == 128 + signal.SIGTERM
    assert "received SIGTERM" in log
    assert "did not exit" in log


_CLEAN_RETURN = """
import os
import signal
from unittest.mock import MagicMock

from punt_lux.display.exit_signal import ExitSignal
from punt_lux.kernel.logging_config import process_diagnostics

with process_diagnostics("daemon", "probe display"):
    runner = MagicMock()
    runner.app_shall_exit = False
    exit_signal = ExitSignal(runner)
    os.kill(os.getpid(), signal.SIGTERM)
    while not runner.app_shall_exit:
        pass
    exit_signal.finish()
    print("survived", flush=True)
"""


def test_a_loop_that_stops_after_sigterm_exits_as_a_failure_and_logs_it_once(
    tmp_path: Path,
) -> None:
    result = subprocess.run(
        [sys.executable, "-c", _CLEAN_RETURN],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        env={**os.environ, "HOME": str(tmp_path), "LUX_LOG_LEVEL": "INFO"},
    )

    log = (tmp_path / ".punt-labs/lux/logs/lux.log").read_text()
    assert result.returncode == 128 + signal.SIGTERM
    assert "survived" not in result.stdout
    assert log.count("received SIGTERM") == 1


def test_a_loop_that_stops_without_a_signal_returns_normally(tmp_path: Path) -> None:
    script = _CLEAN_RETURN.replace(
        "os.kill(os.getpid(), signal.SIGTERM)", "runner.app_shall_exit = True"
    )
    result = subprocess.run(
        [sys.executable, "-c", script],
        capture_output=True,
        text=True,
        timeout=15,
        check=False,
        env={**os.environ, "HOME": str(tmp_path), "LUX_LOG_LEVEL": "INFO"},
    )

    assert result.returncode == 0
    assert "survived" in result.stdout
