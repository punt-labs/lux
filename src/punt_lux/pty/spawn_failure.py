"""A spawned process the daemon could not account for after a failed setup."""

from __future__ import annotations


class ProcessLeftBehindError(RuntimeError):
    """The process forked, setup then failed, and cleanup could not end it.

    The process may still be running, so a retry that launched another shell
    would start a second one. The pid is ``args[0]`` and the cause ``args[1]``.
    """

    @property
    def pid(self) -> int:
        """The process id of the child that may still be running."""
        return int(self.args[0])
