"""ProcessLifecycle -- what each moment of the window's life means to the process."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, Self, final

from imgui_bundle import hello_imgui

from punt_lux.display.glfw_loader import GlfwLibrary

if TYPE_CHECKING:
    from punt_lux.display.connection.connection_thread import ConnectionThread
    from punt_lux.display.connection.owned_files import OwnedFiles
    from punt_lux.display.connection.startup_deadline import StartupDeadline
    from punt_lux.display.connection.wake_gate import WakeGate

logger = logging.getLogger(__name__)

__all__ = ["ProcessLifecycle"]


@final
class ProcessLifecycle:
    """Wires the render loop's window to the connection thread and the process.

    The window opening opens the wake; its first frame stands the startup deadline
    down; its closing stops the connection thread and removes the files the process
    still owns; a dead connection thread ends the Display.
    """

    _wake: WakeGate
    _thread: ConnectionThread
    _deadline: StartupDeadline
    _files: OwnedFiles
    __slots__ = ("_deadline", "_files", "_thread", "_wake")

    def __new__(
        cls,
        *,
        wake: WakeGate,
        thread: ConnectionThread,
        deadline: StartupDeadline,
        files: OwnedFiles,
    ) -> Self:
        self = super().__new__(cls)
        self._wake = wake
        self._thread = thread
        self._deadline = deadline
        self._files = files
        return self

    def window_opened(self) -> None:
        """Open the wake: the connection thread may now wake the idle window."""
        self._wake.open(GlfwLibrary().post_empty_event)

    def first_frame(self) -> None:
        """Stand the startup deadline down: the window paints."""
        self._deadline.disarm()

    def connections_failed(self, error: Exception) -> None:
        """End the Display: one that cannot serve its clients must be restarted."""
        logger.error("the connection thread failed (%r); ending the Display", error)
        hello_imgui.get_runner_params().app_shall_exit = True

    def window_closing(self) -> None:
        """Stop waking the window, stop the connection thread, remove our files."""
        self._wake.close()
        self._thread.stop()
        self._files.remove()
