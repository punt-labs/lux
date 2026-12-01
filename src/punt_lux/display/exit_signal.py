"""SIGTERM -> hello_imgui clean-exit bridge for the ImGui render loop."""

from __future__ import annotations

import signal
import threading
from typing import TYPE_CHECKING, Self, final

from punt_lux.display.exit_deadline import ExitDeadline
from punt_lux.display.signal_watcher import SignalWatcher
from punt_lux.kernel.logging_config import record_signal

if TYPE_CHECKING:
    from imgui_bundle import hello_imgui

__all__ = ["ExitSignal"]

_LOG_WAIT_S = 1.0


@final
class ExitSignal:
    """Arm SIGTERM to request a clean exit from the ImGui loop.

    Python signal handlers only run between Python bytecodes; while the main
    thread is inside ``immapp.run()``'s C++ event loop, a handler that raised
    ``SystemExit`` here would unwind only the Python frames it fires in and
    never reach that loop, so the process would limp on until the
    supervisor's SIGKILL grace window expired. Setting ``app_shall_exit``
    asks the loop itself to stop at its next iteration, so ``before_exit``
    runs and the socket and pid files are cleaned up promptly, the same as
    any other exit path.

    Construct only after ``runner_params`` exists -- a SIGTERM that lands
    before that has nothing to set ``app_shall_exit`` on.
    """

    __slots__ = (
        "_deadline",
        "_logged",
        "_recorded",
        "_runner_params",
        "_terminated",
        "_watcher",
    )

    _deadline: ExitDeadline
    _logged: threading.Event
    _recorded: threading.Lock
    _runner_params: hello_imgui.RunnerParams
    _terminated: bool
    _watcher: SignalWatcher

    def __new__(cls, runner_params: hello_imgui.RunnerParams) -> Self:
        self = super().__new__(cls)
        self._runner_params = runner_params
        self._terminated = False
        self._recorded = threading.Lock()
        self._logged = threading.Event()
        signal.signal(signal.SIGTERM, self._request_exit)
        self._deadline = ExitDeadline()
        self._watcher = SignalWatcher(self._request_exit, self._deadline)
        return self

    def _request_exit(self, *_signal_arguments: object) -> None:
        """Ask the ImGui loop to stop at its next iteration.

        Both the signal handler, which receives the signal number and frame, and
        the watcher thread, which receives nothing, call this. Whichever arrives
        first logs the signal and the other does not log it again. The loser may ask
        the loop to stop before the winner's line is written, so ``finish`` waits
        for the line before the process ends.
        """
        if self._recorded.acquire(blocking=False):
            try:
                record_signal(signal.SIGTERM)
            finally:
                self._logged.set()
        self._terminated = True
        self._runner_params.app_shall_exit = True

    def finish(self) -> None:
        """Exit with failure status when the loop stopped because of SIGTERM.

        A supervisor that restarts only on failure treats a nonzero status as a
        failure, so a Hub that stops an unresponsive Display gets a new one. Exiting
        by SIGTERM itself is not used: systemd counts that as a clean exit under
        ``Restart=on-failure``. A loop that stopped any other way, such as the
        window closing, returns normally. After a SIGTERM it waits up to one second
        for the log line to be written, and only then tells the deadline the loop
        has stopped, so the deadline still bounds that wait.
        """
        if self._terminated:
            self._logged.wait(_LOG_WAIT_S)
            self._deadline.loop_stopped()
            raise SystemExit(128 + signal.SIGTERM)
        self._deadline.loop_stopped()
