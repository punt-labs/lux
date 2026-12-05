"""A spawned process the daemon could not account for after a failed setup."""

from __future__ import annotations

from typing import TYPE_CHECKING, cast

from punt_lux.wire.stream.coded_failure import CodedFailure

if TYPE_CHECKING:
    from punt_lux.pty.process_port import ProcessPort
    from punt_lux.wire.stream.failure_code import FailureCode


class ProcessLeftBehindError(RuntimeError, CodedFailure):
    """The process forked and no session was ever recorded for it.

    Setup failed after the fork. The cleanup then either ended the process or did
    not: the daemon's log says which, and a process that is still held keeps
    running until shutdown ends it. Either way a retry would start a second shell
    or be refused by the token that holds the first, so the failure is a ``fault``
    that is not retryable.
    The pid is ``args[0]``, the cause ``args[1]`` and the process itself
    ``args[2]``, so the daemon can keep trying to end it. The text a caller reads
    names the pid only; the cause stays in the daemon's log.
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

    @property
    def cause(self) -> str:
        """Why setup or cleanup failed; for the daemon's log, not for callers."""
        return str(self.args[1])

    def __str__(self) -> str:
        return f"process {self.pid} started but its session was never recorded"
