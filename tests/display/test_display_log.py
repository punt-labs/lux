"""DisplayLog -- the bounded record of recent events and errors, and its reports."""

from __future__ import annotations

from collections import deque
from typing import TYPE_CHECKING, Any

import pytest

from punt_lux.display.display_log import DisplayLog, LogChannel

if TYPE_CHECKING:
    from collections.abc import Iterator


class TestTheEventsChannel:
    def test_it_keeps_only_the_last_200(self) -> None:
        log = DisplayLog()
        for i in range(250):
            log.record_event({"index": i})

        report = log.report("events", 1000)

        assert report["total_buffered"] == 200
        assert [e["index"] for e in report["events"]] == list(range(50, 250))

    def test_it_reports_fifty_by_default(self) -> None:
        log = DisplayLog()
        for i in range(80):
            log.record_event({"index": i})

        assert len(log.report("events")["events"]) == 50

    def test_a_count_limits_what_is_returned_not_what_is_kept(self) -> None:
        log = DisplayLog()
        for i in range(20):
            log.record_event({"index": i})

        report = log.report("events", 5)

        assert [e["index"] for e in report["events"]] == [15, 16, 17, 18, 19]
        assert report["total_buffered"] == 20


class TestTheErrorsChannel:
    def test_it_keeps_only_the_last_100(self) -> None:
        log = DisplayLog()
        for i in range(150):
            log.record_error("error", f"msg-{i}", f"ctx-{i}")

        report = log.report("errors", 1000)

        assert report["total_buffered"] == 100
        assert report["errors"][0]["message"] == "msg-50"

    def test_it_reports_twenty_by_default(self) -> None:
        log = DisplayLog()
        for i in range(30):
            log.record_error("error", f"msg-{i}")

        assert len(log.report("errors")["errors"]) == 20

    def test_an_error_carries_its_severity_context_and_a_timestamp(self) -> None:
        log = DisplayLog()

        log.record_error("warning", "boom", "query:x")

        (entry,) = log.report("errors")["errors"]
        assert (entry["severity"], entry["message"], entry["context"]) == (
            "warning",
            "boom",
            "query:x",
        )
        assert entry["timestamp"] > 0


class TestTheChannelsAreSeparate:
    def test_an_event_is_not_an_error(self) -> None:
        log = DisplayLog()

        log.record_event({"index": 1})

        assert log.report("errors") == {"errors": [], "total_buffered": 0}

    def test_a_report_ignores_params_it_does_not_know(self) -> None:
        log = DisplayLog()

        assert log.report("events", None, stray=1) == {
            "events": [],
            "total_buffered": 0,
        }


class TestHowManyEntriesAReportReturns:
    @pytest.mark.parametrize("channel", ["events", "errors"])
    def test_a_count_of_zero_returns_none_of_them(self, channel: LogChannel) -> None:
        log = DisplayLog()
        for i in range(5):
            log.record_event({"index": i})
            log.record_error("error", f"msg-{i}")

        report = log.report(channel, 0)

        assert report[channel] == []
        assert report["total_buffered"] == 5

    @pytest.mark.parametrize("channel", ["events", "errors"])
    def test_a_negative_count_is_refused(self, channel: LogChannel) -> None:
        log = DisplayLog()
        log.record_event({"index": 0})

        with pytest.raises(ValueError, match="-5"):
            log.report(channel, -5)

    @pytest.mark.parametrize("channel", ["events", "errors"])
    def test_a_count_larger_than_what_is_buffered_returns_all_of_it(
        self, channel: LogChannel
    ) -> None:
        log = DisplayLog()
        for i in range(3):
            log.record_event({"index": i})
            log.record_error("error", f"msg-{i}")

        assert len(log.report(channel, 50)[channel]) == 3


class _RacingRing(deque[dict[str, Any]]):
    """A ring another thread appends to just after a snapshot is taken."""

    def __iter__(self) -> Iterator[dict[str, Any]]:
        snapshot = list(super().__iter__())
        self.append({"late": True})
        return iter(snapshot)


class TestAReportWhileAnotherThreadRecords:
    def test_the_count_matches_the_entries_returned(self) -> None:
        log = DisplayLog()
        ring = _RacingRing(maxlen=100)
        ring.extend({"index": i} for i in range(3))
        log._rings["errors"] = ring

        report = log.report("errors", 10)

        assert report["total_buffered"] == len(report["errors"])
