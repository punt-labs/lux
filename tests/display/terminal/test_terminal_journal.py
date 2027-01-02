"""What the log and the usage store say about a terminal."""

from __future__ import annotations

import logging
import sqlite3
from contextlib import closing
from typing import TYPE_CHECKING

from punt_lux.display.terminal.input_pauses import InputPauses
from punt_lux.display.terminal.pane_input import PaneInput
from punt_lux.display.terminal.terminal_journal import TerminalJournal
from punt_lux.kernel.usage import capture_usage
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from pathlib import Path

    import pytest

_HUB = HubId("hub.example.com", 7)
_NAME = "Terminal t1.1 of Hub hub.example.com (pid 7)"


def test_the_log_names_the_owning_hub_and_why_input_paused(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    pane = PaneInput(InputPauses().for_hub(_HUB), "t1.1")

    pane.attached(3600.0)
    pane.attached(3600.0)

    assert caplog.messages == [
        f"{_NAME}: shown by this Display",
        (
            f"{_NAME}: input paused because the terminal is 3600 s old and this "
            "Display started later, so keys may have been missed"
        ),
    ]


def test_a_lost_link_names_the_terminal_that_caused_each_pause(
    caplog: pytest.LogCaptureFixture,
) -> None:
    pauses = InputPauses().for_hub(_HUB)
    sender = PaneInput(pauses, "t1.1")
    PaneInput(pauses, "t1.2")
    pauses.hold_for("t1.1")
    pauses.hold_for("t1.2")
    sender.admit()
    caplog.set_level(logging.INFO)

    sender.link_lost()
    sender.link_lost()

    paused = [m for m in caplog.messages if "input paused" in m]
    assert len(paused) == 2
    assert all("the link to terminal t1.1 dropped" in m for m in paused)


def test_dropped_input_is_said_once_and_totalled_on_resume(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    journal = TerminalJournal(_NAME)

    for _ in range(3):
        journal.dropped("paused")
    journal.resumed(12.0)

    assert caplog.messages[1:] == [
        f"{_NAME}: dropping input because input is paused",
        (
            f"{_NAME}: input resumed by Ctrl+Shift+Space after 12.0 s; "
            "3 input writes were dropped"
        ),
    ]


def test_traffic_is_summed_with_reply_times_and_a_repeated_stop_is_silent(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.INFO)
    now = [0.0]
    journal = TerminalJournal(_NAME, lambda: now[0])
    journal.sent()
    now[0] = 0.25
    journal.received(100)

    journal.stopped("disconnected", "the daemon closed the link")
    journal.stopped("disconnected", "the daemon closed the link")

    assert caplog.messages[1:] == [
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
        pane = PaneInput(InputPauses().for_hub(_HUB), "t1.1")
        pane.asked()
        pane.journal.ready()
        pane.admit()
        pane.answered(5)
        pane.attached(3600.0)
        pane.admit()

    database = tmp_path / ".punt-labs" / "lux" / "telemetry.db"
    with closing(sqlite3.connect(database)) as db:
        rows = db.execute("SELECT name, attributes FROM metric_points").fetchall()
    assert {name for name, _ in rows} == {
        "lux.terminal.attach_duration",
        "lux.terminal.reply_duration",
        "lux.terminal.input_pause",
        "lux.terminal.input_dropped",
    }
    assert "hub.example.com" not in str(rows)
    assert "t1.1" not in str(rows)
