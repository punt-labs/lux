"""Logging setup shared by the installed Claude Code hook commands."""

from __future__ import annotations

from typing import final

from punt_lux.kernel.logging_config import configure_logging


@final
class HookCommands:
    """Configure the process-wide log sink for a hook command."""

    __slots__ = ()

    @staticmethod
    def configure_logging() -> None:
        """Route this hook process's log records to the shared Lux sink."""
        configure_logging("lux", "hook")
