"""What the log and the usage store say about a terminal."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING

from punt_lux.display.terminal.remote import RemoteSession
from punt_lux.display.terminal.terminal_journal import TerminalJournal
from punt_lux.kernel.usage import capture_usage
from punt_lux.wire.stream.frames import Frame

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

_NAME = "Terminal t1.1 of Hub hub.example.com (pid 7)"


def test_the_log_names_the_owning_hub_and_why_the_screen_went(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    sent: list[Frame] = []
    session = RemoteSession("t1.1", sent.append, host="hub.example.com", hub_pid=7)

    session.disconnected("the Hub closed the stream")
    session.write(b"secret")
    session.write(b"secret")
    session.close()

    assert caplog.messages == [
        f"{_NAME}: shown by this Display",
        f"{_NAME}: disconnected: the Hub closed the stream",
        f"{_NAME}: dropping input because no program is attached",
        f"{_NAME}: dropped 2 input writes",
        f"{_NAME}: closed: no longer shown by this Display",
    ]
    assert sent == []


def test_traffic_is_summed_with_reply_times_and_a_repeated_stop_is_silent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    now = [0.0]
    journal = TerminalJournal(_NAME, lambda: now[0])
    journal.sent()
    now[0] = 0.25
    journal.received(100)
    caplog.set_level(logging.INFO)

    journal.stopped("disconnected", "the daemon closed the link")
    journal.stopped("disconnected", "the daemon closed the link")

    assert caplog.messages == [
        (
            f"{_NAME}: 0 s: 1 input writes, 100 output bytes, reply time median "
            "250 ms, p95 250 ms, max 250 ms over 1 replies"
        ),
        f"{_NAME}: disconnected: the daemon closed the link",
    ]


def test_usage_holds_counts_and_timings_without_names(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setenv("HOME", str(tmp_path))
    for key in ("PUNT_TELEMETRY", "LUX_TELEMETRY", "PUNT_TELEMETRY_EXPORTER"):
        monkeypatch.delenv(key, raising=False)

    with capture_usage():
        journal = TerminalJournal(_NAME)
        journal.asked()
        journal.ready()
        journal.sent()
        journal.received(5)
        journal.dropped()

    database = tmp_path / ".punt-labs" / "lux" / "telemetry.db"
    with closing(sqlite3.connect(database)) as db:
        rows = db.execute("SELECT name, attributes FROM metric_points").fetchall()
    assert {name for name, _ in rows} == {
        "lux.terminal.attach_duration",
        "lux.terminal.reply_duration",
        "lux.terminal.input_dropped",
    }
    assert "hub.example.com" not in str(rows)
    assert "t1.1" not in str(rows)
