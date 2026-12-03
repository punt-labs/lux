"""A spawned process the daemon could not account for after a failed setup."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

if TYPE_CHECKING:
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.wire.stream.failure_code import FailureCode


class ProcessLeftBehindError(RuntimeError):
    """The process forked, setup then failed, and cleanup could not end it.

    The process may still be running, so a retry that launched another shell
    would start a second one: the failure is a ``fault`` that is not retryable.
    The pid is ``args[0]``, the cause ``args[1]`` and the process itself
    ``args[2]``, so the daemon can keep trying to end it.
    """

    @property
    def pid(self) -> int:
        """The process id of the child that may still be running."""
        return int(self.args[0])

    @property
    def process(self) -> ProcessPort:
        """The process the daemon must still end."""
        return cast("ProcessPort", self.args[2])

    @property
    def failure(self) -> tuple[FailureCode, bool]:
        """The reply category and whether the same request may be retried."""
        return "fault", False

    def __str__(self) -> str:
        return (
            f"process {self.pid} may still be running after a failed start: "
            f"{self.args[1]}"
        )
