"""The record names the token behind each held session, and only held ones."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING

from punt_lux.pty.launch_record import LaunchRecord
from punt_lux.wire.stream.new_request import NewRequest

if TYPE_CHECKING:
    import pytest


def logged(caplog: pytest.LogCaptureFixture) -> str:
    return " ".join(record.getMessage() for record in caplog.records)


def test_a_survivor_is_logged_with_its_token(caplog: pytest.LogCaptureFixture) -> None:
    record = LaunchRecord()
    record.remember("t0.1", NewRequest(1, token="abc"), {"t0.1"})
    with caplog.at_level(logging.ERROR, logger="punt_lux.pty.launch_record"):
        record.log_survivors({"t0.1": 77})
    assert "pid 77" in logged(caplog)
    assert "token abc)" in logged(caplog)


def test_a_survivor_launched_without_a_token_says_none(
    caplog: pytest.LogCaptureFixture,
) -> None:
    record = LaunchRecord()
    record.remember("t0.1", NewRequest(1, token=""), {"t0.1"})
    with caplog.at_level(logging.ERROR, logger="punt_lux.pty.launch_record"):
        record.log_survivors({"t0.1": 77})
    assert "token none)" in logged(caplog)


def test_a_session_no_longer_held_is_forgotten(
    caplog: pytest.LogCaptureFixture,
) -> None:
    record = LaunchRecord()
    record.remember("t0.1", NewRequest(1, token="abc"), {"t0.1"})
    record.remember("t0.2", NewRequest(1, token="def"), {"t0.2"})
    with caplog.at_level(logging.ERROR, logger="punt_lux.pty.launch_record"):
        record.log_survivors({"t0.1": 1, "t0.2": 2})
    text = logged(caplog)
    assert "token none)" in text
    assert "token def)" in text
