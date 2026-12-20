"""One run of a stand-in command-line tool, as an applet service makes it."""

from __future__ import annotations

from typing import final

from punt_lux.applets.process_child import ProcessChild, ProcessLeash

__all__ = ["ToolRun"]

_TIMEOUT_SECONDS = 60


@final
class ToolRun:
    """Run ``tool list`` on the current leash and return what it wrote."""

    __slots__ = ()

    def completed(self) -> str:
        """Return the tool's stdout; cancellation raises ``ProcessCancelledError``."""
        child = ProcessChild(["tool", "list"], ProcessLeash.current())
        return child.output(_TIMEOUT_SECONDS).stdout
