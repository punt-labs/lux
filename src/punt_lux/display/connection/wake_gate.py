"""WakeGate -- wakes the idle render loop once GLFW can be called."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

__all__ = ["WakeGate"]


def _no_wake() -> None:
    """Stand in for the wake until the render thread supplies the real one."""


@final
class WakeGate:
    """Closed at construction; the render thread opens it with the real wake.

    The connection thread starts before GLFW is initialised, so it cannot hold
    a live GLFW function. It holds this gate. ``wake`` on a closed gate does
    nothing; a wake lost before the gate opens is harmless because the first
    frame after the window exists drains the inbox.
    """

    _is_open: threading.Event
    _wake: Callable[[], None]
    __slots__ = ("_is_open", "_wake")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._is_open = threading.Event()
        self._wake = _no_wake
        return self

    @property
    def is_open(self) -> bool:
        """Whether the render thread has supplied the wake."""
        return self._is_open.is_set()

    def open(self, wake: Callable[[], None]) -> None:
        """Supply the wake, then mark the gate open.

        The callable is set first and the event second, so a reader that sees
        the gate open always sees the callable.
        """
        self._wake = wake
        self._is_open.set()

    def close(self) -> None:
        """Stop waking: the window is going away."""
        self._is_open.clear()

    def wake(self) -> None:
        """Wake the render loop if the gate is open; otherwise do nothing."""
        if self._is_open.is_set():
            self._wake()
