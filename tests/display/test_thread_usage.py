"""ThreadUsage -- what the calling thread has used, and what the platform cannot say."""

from __future__ import annotations

import sys
import threading
import time
from typing import TYPE_CHECKING

import pytest

from punt_lux.display.thread_usage import (
    ProcessUsage,
    ThreadUsage,
    ThreadUsageReader,
    UsageReading,
)

if TYPE_CHECKING:
    from pathlib import Path


def _reader(schedstat: Path, faults: int | None = 7) -> ThreadUsageReader:
    return ThreadUsageReader(
        cpu_clock=lambda: 1.5, schedstat=schedstat, major_faults=lambda: faults
    )


def _schedstat(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "schedstat"
    path.write_text(text)
    return path


class TestReading:
    def test_the_figures_come_from_their_three_sources(self, tmp_path: Path) -> None:
        stat = _schedstat(tmp_path, "1500000000 250000000 12\n")

        assert _reader(stat).read() == ThreadUsage(1.5, 0.25, 7)

    def test_a_kernel_with_no_schedstat_file_cannot_give_the_wait(
        self, tmp_path: Path
    ) -> None:
        assert _reader(tmp_path / "absent").read().waiting_s is None

    def test_a_read_that_fails_for_any_system_reason_cannot_give_the_wait(
        self, tmp_path: Path
    ) -> None:
        # A directory stands for any failure other than a missing file.
        assert _reader(tmp_path).read().waiting_s is None

    def test_a_kernel_that_keeps_no_scheduling_figures_cannot_give_the_wait(
        self, tmp_path: Path
    ) -> None:
        # Such a kernel prints zeros even for a thread that has plainly run.
        stat = _schedstat(tmp_path, "0 0 0\n")

        assert _reader(stat).read().waiting_s is None

    def test_a_platform_without_per_thread_faults_says_none(
        self, tmp_path: Path
    ) -> None:
        stat = _schedstat(tmp_path, "1 0 1\n")

        assert _reader(stat, faults=None).read().major_faults is None

    @pytest.mark.skipif(sys.platform != "linux", reason="Linux counters")
    def test_linux_gives_every_figure_for_this_thread(self) -> None:
        usage = ThreadUsageReader.standard().read()

        assert usage.waiting_s is not None
        assert usage.major_faults is not None

    @pytest.mark.skipif(sys.platform != "darwin", reason="macOS has neither")
    def test_macos_gives_neither_the_wait_nor_the_faults(self) -> None:
        usage = ThreadUsageReader.standard().read()

        assert (usage.waiting_s, usage.major_faults) == (None, None)


class TestTheChangeBetweenTwoReadings:
    def test_each_figure_is_the_difference(self) -> None:
        change = ThreadUsage(3.0, 2.0, 10).since(ThreadUsage(1.0, 0.5, 4))

        assert change == ThreadUsage(2.0, 1.5, 6)

    def test_an_unavailable_figure_stays_unavailable(self) -> None:
        change = ThreadUsage(3.0, None, None).since(ThreadUsage(1.0, 0.5, 4))

        assert change == ThreadUsage(2.0, None, None)

    def test_a_figure_the_earlier_reading_lacks_is_unavailable(self) -> None:
        # The later running total alone says nothing about the change.
        change = ThreadUsage(3.0, 2.0, 10).since(ThreadUsage(1.0, None, None))

        assert change == ThreadUsage(2.0, None, None)


class TestDescribing:
    def test_the_rest_of_the_span_is_what_was_neither_run_nor_waited(self) -> None:
        text = ThreadUsage(0.25, 1.0, 3).describe(5.0)

        assert text == (
            "running 0.25 s, waiting for a processor 1.00 s, "
            "otherwise 3.75 s, major page faults 3"
        )

    def test_unavailable_figures_are_named_as_such_and_never_as_zero(self) -> None:
        text = ThreadUsage(0.25, None, None).describe(5.0)

        assert text == (
            "running 0.25 s, waiting for a processor unavailable, "
            "otherwise (including any wait for a processor) 4.75 s, "
            "major page faults unavailable"
        )

    def test_the_rest_is_never_negative(self) -> None:
        # The two clocks are read a moment apart from the wall clock.
        assert "otherwise 0.00 s" in ThreadUsage(5.001, 0.0, 0).describe(5.0)


class TestTheWholeProcess:
    def test_each_figure_is_the_difference(self) -> None:
        change = ProcessUsage(3.0, 10).since(ProcessUsage(1.0, 4))

        assert change == ProcessUsage(2.0, 6)

    def test_it_is_described_apart_from_the_threads_figures(self) -> None:
        text = ProcessUsage(2.5, 38391).describe()

        assert text == "processor time 2.50 s, major page faults 38391"

    def test_a_reading_holds_the_thread_and_its_process(self) -> None:
        later = UsageReading(ThreadUsage(3.0, None, None), ProcessUsage(9.0, 70))
        earlier = UsageReading(ThreadUsage(1.0, None, None), ProcessUsage(2.0, 20))

        assert later.since(earlier) == UsageReading(
            ThreadUsage(2.0, None, None), ProcessUsage(7.0, 50)
        )

    @pytest.mark.skipif(sys.platform != "linux", reason="Linux counters")
    def test_another_threads_work_counts_for_the_process_only(self) -> None:
        reader = ThreadUsageReader.standard()
        work_s = 0.2

        def burn() -> None:
            end = time.thread_time() + work_s
            while time.thread_time() < end:
                pass

        before = UsageReading(reader.read(), ProcessUsage.read())
        worker = threading.Thread(target=burn)
        worker.start()
        worker.join()
        change = UsageReading(reader.read(), ProcessUsage.read()).since(before)

        assert change.process.cpu_s >= work_s * 0.9
        assert change.thread.running_s < work_s / 2
