"""Coalesce inbox transitions until the socket writer is ready to send."""

from __future__ import annotations

import asyncio
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.wire.model.messages.inbox_checkpoint import InboxCheckpoint
from punt_lux.wire.model.messages.inbox_frame import InboxFrame

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.wire.model.messages.listen import ServerFrame

__all__ = ["InboxNotice"]


class _NoticeQueue(Protocol):
    """A listener queue can also carry work private to its writer."""

    def put_nowait(self, item: ServerFrame | InboxNotice, /) -> None: ...


@final
class InboxNotice:
    """One socket's readiness signal. All mutations run under its inbox lock.

    Enqueue a token, not a snapshot. A burst can occupy at most one queued
    slot behind a slow write. The writer samples the newest revision when it
    takes the token. An empty-to-full transition after a drain gets a fresh
    revision even if the writer never saw the intervening empty state.
    """

    __slots__ = (
        "_announced",
        "_loop",
        "_on_read",
        "_outbound",
        "_pending",
        "_queued",
        "_rearm",
        "_revision",
    )
    _rearm: bool
    _loop: asyncio.AbstractEventLoop
    _outbound: _NoticeQueue
    _announced: bool
    _pending: bool
    _queued: bool
    _revision: int
    # None for a listener that is not told of reads and hears nothing from them.
    _on_read: Callable[[], None] | None

    def __new__(
        cls,
        outbound: _NoticeQueue,
        # None keeps one notice per burst until the backlog drains.
        on_read: Callable[[], None] | None = None,
    ) -> Self:
        """Queue tokens on ``outbound``.

        With ``on_read``, a read answers the outstanding notice: it is called on
        this loop, and the next publication queues a token despite any backlog.
        """
        self = super().__new__(cls)
        self._loop = asyncio.get_running_loop()
        self._outbound = outbound
        self._announced = self._pending = self._queued = False
        self._revision = 0
        self._rearm = False
        self._on_read = on_read
        return self

    def checkpoint(self, request: int) -> None:
        """Return the current revision without advancing or sampling the writer."""
        self._rearm = self._pending
        self._outbound.put_nowait(InboxCheckpoint(id=request, revision=self._revision))

    def read(self) -> None:
        """Record that the owner read a message, for a listener that asked."""
        if self._on_read is None:
            return
        self._rearm = True
        try:
            self._loop.call_soon_threadsafe(self._on_read)
        except RuntimeError:
            # A closed loop has no notice left to repeat.
            self._rearm = False

    def observe(self, depth: int, *, published: bool = False) -> None:
        """Schedule at most one writer token; never call the socket from a producer."""
        # An older backlog survives opt-in. Only a fresh publication can
        # start another burst while that backlog remains in the queue.
        if self._pending == bool(depth) and not (published and self._rearm):
            return
        self._advance(pending=bool(depth))

    def _advance(self, *, pending: bool) -> None:
        """Count every transition, even when multiple revisions share one token."""
        self._rearm = False
        self._pending = pending
        self._revision += 1
        if self._queued:
            return
        self._queued = True
        try:
            self._loop.call_soon_threadsafe(self._outbound.put_nowait, self)
        except RuntimeError:
            # A closed loop cannot consume a token. A reconnect samples afresh.
            self._queued = False

    def sample(self) -> InboxFrame | None:
        """Suppress an already drained burst unless a prior notice needs clearing."""
        if not self._queued:
            return None
        self._queued = False
        if not self._pending and not self._announced:
            return None
        self._announced = self._pending
        return InboxFrame(revision=self._revision, pending=self._pending)
