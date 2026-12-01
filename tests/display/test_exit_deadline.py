"""The exit deadline ends the process unless the loop stops in time."""

from __future__ import annotations

import logging
import signal
import subprocess
import sys
import threading
from unittest.mock import patch

import pytest

from punt_lux.display.exit_deadline import ExitDeadline
from punt_lux.hub.recovery import _REAP_TIMEOUT


def _enforced(deadline: ExitDeadline) -> list[int]:
    """Run the enforcement on this thread; return the exit codes it used."""
    codes: list[int] = []
    with patch("punt_lux.display.exit_deadline.os._exit", codes.append):
        deadline._enforce()
    return codes


def test_the_grace_is_shorter_than_the_hub_reap_timeout() -> None:
    # The Hub sends SIGKILL when its reap timeout runs out; the forced exit must
    # come first or it never runs in the case the Hub triggers.
    assert ExitDeadline.GRACE_S + ExitDeadline.LOG_WAIT_S < _REAP_TIMEOUT


def test_a_loop_that_stops_within_the_grace_is_not_forced(
    caplog: pytest.LogCaptureFixture,
) -> None:
    deadline = ExitDeadline(grace_s=30.0)
    deadline.loop_stopped()  # the stop is reported before the grace could run out

    codes = _enforced(deadline)

    assert codes == []
    assert "did not exit" not in caplog.text


def test_a_stuck_loop_is_forced_to_exit_143_and_the_log_says_cleanup_is_skipped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with (
        caplog.at_level(logging.ERROR),
        patch.object(ExitDeadline, "LOG_WAIT_S", 5.0),  # a ceiling; the line ends it
    ):
        codes = _enforced(ExitDeadline(grace_s=0.0))

    assert codes == [128 + signal.SIGTERM]
    assert "cleanup is skipped" in caplog.text


def test_a_log_handler_that_blocks_still_gets_a_fixed_line_on_stderr_and_the_exit() -> (
    None
):
    release = threading.Event()
    writes: list[tuple[int, bytes]] = []

    def blocked(_self: ExitDeadline) -> None:
        release.wait(30)

    def record_write(fd: int, data: bytes) -> int:
        writes.append((fd, data))
        return len(data)

    try:
        with (
            patch.object(ExitDeadline, "_log", blocked),
            patch.object(ExitDeadline, "LOG_WAIT_S", 0.0),
            patch("punt_lux.display.exit_deadline.os.write", record_write),
        ):
            codes = _enforced(ExitDeadline(grace_s=0.0))
    finally:
        release.set()

    assert codes == [128 + signal.SIGTERM]
    assert [fd for fd, _ in writes] == [2]
    assert b"did not exit" in writes[0][1]


_BLOCKED_LOG = """
import threading
import time

import punt_lux.display.exit_deadline as module


class Blocked:
    def error(self, *_args, **_kwargs):
        threading.Event().wait()


module.logger = Blocked()
module.ExitDeadline(grace_s=0.1).arm()
time.sleep(20)
"""


@pytest.mark.slow
def test_a_blocked_logger_still_leaves_a_line_on_stderr_and_exits_143() -> None:
    result = subprocess.run(
        [sys.executable, "-c", _BLOCKED_LOG],
        capture_output=True,
        timeout=15,
        check=False,
    )

    assert result.returncode == 128 + signal.SIGTERM
    assert b"did not exit" in result.stderr
