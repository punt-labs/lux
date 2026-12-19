"""NoLifecycle -- the window lifecycle of a render loop that no process owns."""

from __future__ import annotations

from typing import final

__all__ = ["NoLifecycle"]


@final
class NoLifecycle:
    """Ignores every moment: a render loop built for a test owns no thread or file."""

    __slots__ = ()

    def window_opened(self) -> None:
        """Do nothing: nothing waits for the window."""

    def first_frame(self) -> None:
        """Do nothing: no deadline is armed."""

    def window_closing(self) -> None:
        """Do nothing: there is nothing to release."""

    def connections_failed(self, error: Exception) -> None:
        """Do nothing: there is no connection thread."""
