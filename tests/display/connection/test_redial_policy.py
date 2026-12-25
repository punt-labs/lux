"""A refused hello holds the redial off for the long interval, however it was worded."""

from __future__ import annotations

from contextlib import AbstractContextManager
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from punt_lux.display.connection.redial_policy import RECONNECT_S, RedialPolicy


class _Clock:
    now: float

    def __new__(cls) -> _Clock:
        self = super().__new__(cls)
        self.now = 100.0
        return self


def _policy(
    clock: _Clock,
) -> tuple[RedialPolicy, AbstractContextManager[SimpleNamespace]]:
    patched = patch(
        "punt_lux.display.connection.redial_policy.time",
        SimpleNamespace(monotonic=lambda: clock.now),
    )
    return RedialPolicy(lambda: Path("/nonexistent/pty.sock")), patched


def test_a_hello_refusal_takes_the_long_backoff() -> None:
    clock = _Clock()
    policy, patched = _policy(clock)
    with (
        patched,
        patch("punt_lux.display.connection.redial_policy.TerminalConnection") as dial,
    ):
        policy.failed("mismatch; restart luxd-pty", is_refusal=True, is_idle=False)
        clock.now += RECONNECT_S * 5
        assert policy.dial() is None  # a short reconnect would have dialled by now
        clock.now += 30
        assert policy.dial() is dial.return_value


def test_any_other_failure_redials_after_the_short_interval() -> None:
    clock = _Clock()
    policy, patched = _policy(clock)
    with (
        patched,
        patch("punt_lux.display.connection.redial_policy.TerminalConnection") as dial,
    ):
        policy.failed("gone", is_refusal=False, is_idle=False)
        clock.now += RECONNECT_S + 0.5
        assert policy.dial() is dial.return_value


def test_a_dial_is_due_at_once_before_any_failure() -> None:
    policy, patched = _policy(_Clock())
    with patched:
        assert policy.seconds_until_due() == 0.0
