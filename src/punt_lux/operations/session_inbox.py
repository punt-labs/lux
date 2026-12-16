"""``SessionInbox`` -- what the operations layer needs of a session's inbox."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol

if TYPE_CHECKING:
    from punt_lux.wire.model.messages.observer import ObserverMessage

__all__ = ["SessionInbox"]


class SessionInbox(Protocol):
    """One session's inbox, already bound: a wait on it can never see another's."""

    async def take(self, timeout: float) -> ObserverMessage | None:
        """Return the next message, parking up to ``timeout``; ``None`` if none came.

        Raises:
            InboxClosedError: the inbox closed before or while waiting.
        """
        ...
