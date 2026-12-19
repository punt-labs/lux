"""WindowLifecycle -- what the render loop tells the process about its window."""

from __future__ import annotations

from typing import Protocol

__all__ = ["WindowLifecycle"]


class WindowLifecycle(Protocol):
    """The moments of the window's life the owning process cares about.

    The render loop calls these on the render thread; the process owns the
    connection thread, the startup deadline and the files, so it decides what each
    moment means.
    """

    def window_opened(self) -> None:
        """GLFW and the window are ready: the render loop can be woken."""
        ...

    def first_frame(self) -> None:
        """Note that the first frame is painting: the window works."""
        ...

    def window_closing(self) -> None:
        """Stop serving and release what the process owns: the window is closing."""
        ...

    def connections_failed(self, error: Exception) -> None:
        """End the Display: the connection thread died."""
        ...
