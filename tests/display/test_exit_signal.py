"""Arm SIGTERM only once runner_params exists."""

from __future__ import annotations

import signal
import threading
from unittest.mock import MagicMock, patch

import pytest

from punt_lux.display.exit_signal import ExitSignal


class _Gate:
    """Stands in for the ``logged`` event: waiting on it lets the writer finish."""

    def __init__(self, release: threading.Event, writer: threading.Thread) -> None:
        self._release = release
        self._writer = writer

    def wait(self, _timeout: float | None = None) -> bool:
        self._release.set()
        self._writer.join()
        return True

    def set(self) -> None:
        pass


class _BlockedWinner:
    """The thread that wins the race to log and is held in the middle of it."""

    def __init__(self, exit_signal: ExitSignal, order: list[str]) -> None:
        self._order = order
        self._release = threading.Event()
        self._started = threading.Event()
        self._thread = threading.Thread(target=exit_signal._request_exit)
        self.gate = _Gate(self._release, self._thread)

    def record(self, _number: int) -> None:
        self._started.set()
        self._release.wait()
        self._order.append("logged")

    def start(self) -> None:
        self._thread.start()
        self._started.wait()


class TestExitSignal:
    def test_sets_app_shall_exit_rather_than_raising(self) -> None:
        # A SystemExit raised from the handler would only unwind Python frames;
        # while the main thread is inside immapp.run()'s C++ loop it would never
        # be seen, and the process would limp until the supervisor's SIGKILL
        # grace window expired. app_shall_exit asks the loop
        # itself to stop, so before_exit cleanup still runs.
        runner_params = MagicMock()
        runner_params.app_shall_exit = False
        with (
            patch("punt_lux.display.exit_signal.signal.signal"),
            patch("punt_lux.display.exit_signal.SignalWatcher"),
        ):
            exit_signal = ExitSignal(runner_params)

        exit_signal._request_exit(15, None)

        assert runner_params.app_shall_exit is True

    def test_the_watcher_asks_the_loop_to_stop(self) -> None:
        # The watcher runs on its own thread and is no signal handler, so what it
        # calls must set the same flag the handler sets.
        runner_params = MagicMock()
        runner_params.app_shall_exit = False
        with (
            patch("punt_lux.display.exit_signal.signal.signal"),
            patch("punt_lux.display.exit_signal.SignalWatcher") as watcher,
        ):
            ExitSignal(runner_params)

        request_exit = watcher.call_args[0][0]
        request_exit()

        assert runner_params.app_shall_exit is True

    def test_arms_sigterm_on_construction(self) -> None:
        # Construction is the only opportunity to register the handler.
        runner_params = MagicMock()
        with (
            patch("punt_lux.display.exit_signal.signal.signal") as sig,
            patch("punt_lux.display.exit_signal.SignalWatcher"),
        ):
            ExitSignal(runner_params)

        assert sig.call_args[0][0] == signal.SIGTERM


class TestSignalRecord:
    # The loop can stop and the process end before the watcher thread runs, so the
    # handler path must record the signal itself; the watcher path must not record
    # it a second time.
    def _armed(self) -> ExitSignal:
        with (
            patch("punt_lux.display.exit_signal.signal.signal"),
            patch("punt_lux.display.exit_signal.SignalWatcher"),
        ):
            return ExitSignal(MagicMock())

    def test_the_handler_records_the_signal_before_asking_the_loop_to_stop(
        self,
    ) -> None:
        order: list[str] = []

        class Runner:
            @property
            def app_shall_exit(self) -> bool:
                return False

            @app_shall_exit.setter
            def app_shall_exit(self, _value: bool) -> None:
                order.append("stop")

        with (
            patch("punt_lux.display.exit_signal.signal.signal"),
            patch("punt_lux.display.exit_signal.SignalWatcher"),
        ):
            exit_signal = ExitSignal(Runner())  # type: ignore[arg-type]

        def record(_number: int) -> None:
            order.append("record")

        with patch("punt_lux.display.exit_signal.record_signal", record):
            exit_signal._request_exit(signal.SIGTERM, None)

        assert order == ["record", "stop"]

    def test_finish_waits_for_the_winner_of_the_race_to_write_the_log(self) -> None:
        exit_signal = self._armed()
        order: list[str] = []
        winner = _BlockedWinner(exit_signal, order)
        exit_signal._logged = winner.gate  # type: ignore[assignment]

        with patch("punt_lux.display.exit_signal.record_signal", winner.record):
            winner.start()
            exit_signal._request_exit()  # the loser returns at once
            with pytest.raises(SystemExit):
                exit_signal.finish()

        assert order == ["logged"]

    def test_finish_cancels_the_deadline_only_after_the_log_line_is_written(
        self,
    ) -> None:
        order: list[str] = []
        with (
            patch("punt_lux.display.exit_signal.signal.signal"),
            patch("punt_lux.display.exit_signal.SignalWatcher"),
            patch("punt_lux.display.exit_signal.ExitDeadline") as deadline,
        ):
            exit_signal = ExitSignal(MagicMock())
        winner = _BlockedWinner(exit_signal, order)
        exit_signal._logged = winner.gate  # type: ignore[assignment]
        deadline.return_value.loop_stopped.side_effect = lambda: order.append("stopped")

        with patch("punt_lux.display.exit_signal.record_signal", winner.record):
            winner.start()
            exit_signal._request_exit()  # the loser stops the loop at once
            with pytest.raises(SystemExit):
                exit_signal.finish()

        assert order == ["logged", "stopped"]

    def test_finish_tells_the_deadline_the_loop_has_stopped(self) -> None:
        with (
            patch("punt_lux.display.exit_signal.signal.signal"),
            patch("punt_lux.display.exit_signal.SignalWatcher"),
            patch("punt_lux.display.exit_signal.ExitDeadline") as deadline,
        ):
            exit_signal = ExitSignal(MagicMock())

        exit_signal.finish()

        deadline.return_value.loop_stopped.assert_called_once_with()

    def test_the_handler_and_the_watcher_together_record_once(self) -> None:
        exit_signal = self._armed()
        with patch("punt_lux.display.exit_signal.record_signal") as record:
            exit_signal._request_exit(signal.SIGTERM, None)
            exit_signal._request_exit()

        record.assert_called_once()

    def test_finish_exits_with_the_sigterm_failure_status(self) -> None:
        exit_signal = self._armed()
        with patch("punt_lux.display.exit_signal.record_signal"):
            exit_signal._request_exit()

        with pytest.raises(SystemExit) as stop:
            exit_signal.finish()

        assert stop.value.code == 128 + signal.SIGTERM

    def test_finish_returns_when_no_signal_arrived(self) -> None:
        exit_signal = self._armed()

        exit_signal.finish()
