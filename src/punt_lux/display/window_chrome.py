# pyright: reportMissingModuleSource=false
"""Commands on the live application window: always-on-top, size, and quit.

The menu model says what an item does; this says how the window does it. It is
the one place the menus reach the hello_imgui runner, so the model stays a
description a test can render without a window on screen.
"""

from __future__ import annotations

import logging
import os
import threading
import time
from importlib import import_module
from typing import Any, Protocol, Self, cast, final

from imgui_bundle import hello_imgui

from punt_lux.display.default_window_size import DefaultWindowSize
from punt_lux.display.glfw_window import GlfwWindow

logger = logging.getLogger(__name__)

__all__ = ["WindowChrome", "WindowChromeCommands"]

# The watchdog window after Quit is asked for and before the loop is
# forcibly torn down. A healthy frame lands in tens of milliseconds; five
# seconds is generous for a shutdown path (draining sockets, unlinking
# files) and short enough that a stuck loop does not force the operator
# to force-quit from Activity Monitor.
_QUIT_WATCHDOG_SECONDS = 5.0


class WindowChromeCommands(Protocol):
    """The window commands the display's built-in menus offer."""

    def top_most(self) -> bool:
        """Return whether the window floats above other applications."""
        ...

    def set_top_most(self, *, on: bool) -> None:
        """Float the window above other applications, or stop doing so."""

    def reset_size(self) -> None:
        """Return the window to the size Lux starts at."""

    def quit(self) -> None:
        """Ask the application to exit after this frame."""


@final
class WindowChrome:
    """Drive the running hello_imgui runner's window parameters."""

    __slots__ = ()

    def __new__(cls) -> Self:
        return super().__new__(cls)

    def top_most(self) -> bool:
        """Return whether the window floats above other applications."""
        return bool(self._window_params().top_most)

    def set_top_most(self, *, on: bool) -> None:
        """Float the window above other applications, or stop doing so."""
        self._window_params().top_most = on

    def reset_size(self) -> None:
        """Return the window to the default size for the monitor it is on."""
        x, y = self._window_origin()
        hello_imgui.change_window_size(DefaultWindowSize.on_monitor_at(x, y).size())

    @staticmethod
    def _window_origin() -> tuple[int, int]:
        """Return the window's top-left corner in screen coordinates."""
        address = cast(
            "int", import_module("imgui_bundle.hello_imgui").get_glfw_window_address()
        )
        window = GlfwWindow(address)
        x, y, _width, _height = window.placement()
        return x, y

    def quit(self) -> None:
        """Ask the application to exit, and force the exit if nothing does.

        Two paths converge on the exit. The cooperative path sets
        ``app_shall_exit`` for the imgui loop to notice on its next
        iteration. A watchdog thread calls ``os._exit(0)`` after
        ``_QUIT_WATCHDOG_SECONDS`` in case the frame loop itself is wedged
        and never polls the flag. Without the watchdog a stuck display
        leaves the operator no in-window way out, which is the failure this
        method exists to prevent. Quit deliberately does not send SIGTERM:
        that signal marks a recovery stop, which a supervisor restarts.
        """
        logger.info("Quit requested -- app_shall_exit + watchdog")
        hello_imgui.get_runner_params().app_shall_exit = True
        threading.Thread(
            target=self._watchdog, name="WindowChrome.quit-watchdog", daemon=True
        ).start()

    @staticmethod
    def _watchdog() -> None:
        """Force-exit the process if a clean shutdown does not land in time."""
        time.sleep(_QUIT_WATCHDOG_SECONDS)
        logger.warning(
            "Clean exit did not land within %.1fs -- forcing os._exit",
            _QUIT_WATCHDOG_SECONDS,
        )
        os._exit(0)

    @staticmethod
    def _window_params() -> Any:  # hello_imgui ships no stubs for AppWindowParams
        """Return the live runner's window parameters."""
        return hello_imgui.get_runner_params().app_window_params
