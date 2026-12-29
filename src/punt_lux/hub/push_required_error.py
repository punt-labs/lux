"""PushRequiredError — owned content asked for by an owner nothing can tell."""

from __future__ import annotations

__all__ = ["PushRequiredError"]


class PushRequiredError(Exception):
    """Raised when a connection with no way to be told asks for owned content.

    An owner hears that its frame ended on a listen leg or in an inbox; one with
    neither could never learn it.
    """
