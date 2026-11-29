"""PushRequiredError — an operation that needs a live listen leg, asked without one."""

from __future__ import annotations

__all__ = ["PushRequiredError"]


class PushRequiredError(Exception):
    """Raised when a connection with no attached listen leg asks for owned content.

    Owned content is cleaned up when its owner's leg detaches, so an owner with no
    leg could never start its own cleanup.
    """
