"""The one failure type every demo-stack operation raises."""

from __future__ import annotations


class StackError(RuntimeError):
    """The stack could not start, was not running, or an operation failed.

    The message says what failed and how to fix it.
    """

    def report(self) -> str:
        """Return the message followed by any notes added on the way up."""
        return "\n".join([str(self), *getattr(self, "__notes__", [])])


class StackInterruptedError(StackError):
    """A signal arrived during ``start``; the stack is being rolled back.

    Retry loops must let this through instead of treating it as a failed attempt.
    """
