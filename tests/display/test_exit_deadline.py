"""The exit deadline ends the process unless the loop stops in time."""

from __future__ import annotations

import logging
import signal
import threading
from typing import TYPE_CHECKING
from unittest.mock import patch

from punt_lux.display.exit_deadline import ExitDeadline
from punt_lux.hub.recovery import _REAP_TIMEOUT

if TYPE_CHECKING:
    import pytest


def _armed(deadline: ExitDeadline, wait_s: float) -> tuple[bool, list[int]]:
    """Arm the deadline and report whether the process was forced to exit, and how."""
    codes: list[int] = []
    forced = threading.Event()

    def record(code: int) -> None:
        codes.append(code)
        forced.set()

    with patch("punt_lux.display.exit_deadline.os._exit", record):
        deadline.arm()
        return forced.wait(wait_s), codes


def test_the_grace_is_shorter_than_the_hub_reap_timeout() -> None:
    # The Hub sends SIGKILL when its reap timeout runs out; the forced exit must
    # come first or it never runs in the case the Hub triggers.
    assert ExitDeadline.GRACE_S < _REAP_TIMEOUT


def test_a_loop_that_stops_within_the_grace_is_not_forced(
    caplog: pytest.LogCaptureFixture,
) -> None:
    deadline = ExitDeadline(grace_s=0.5)
    threading.Timer(0.1, deadline.loop_stopped).start()

    was_forced, _ = _armed(deadline, wait_s=1.0)

    assert not was_forced
    assert "did not exit" not in caplog.text


def test_a_stuck_loop_is_forced_to_exit_143_and_the_log_says_cleanup_is_skipped(
    caplog: pytest.LogCaptureFixture,
) -> None:
    with caplog.at_level(logging.ERROR):
        was_forced, codes = _armed(ExitDeadline(grace_s=0.05), wait_s=5.0)

    assert was_forced
    assert codes == [128 + signal.SIGTERM]
    assert "cleanup is skipped" in caplog.text


def test_a_log_handler_that_blocks_does_not_defeat_the_forced_exit() -> None:
    release = threading.Event()
    deadline = ExitDeadline(grace_s=0.05)

    def blocked(_self: ExitDeadline) -> None:
        release.wait(30)

    try:
        with patch.object(ExitDeadline, "_log", blocked):
            was_forced, codes = _armed(deadline, wait_s=5.0)
    finally:
        release.set()

    assert was_forced
    assert codes == [128 + signal.SIGTERM]
