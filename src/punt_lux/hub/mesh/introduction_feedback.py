"""Deliver Display decisions to the publisher for that Display only."""

from __future__ import annotations

import asyncio
from contextlib import contextmanager
from threading import Lock
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from collections.abc import Generator

    from punt_lux.wire.model.messages.connect_message import MeshDeclaration


@final
class IntroductionFeedback:
    """Coalesce reader-thread refusals and schedule retries on the Hub loop."""

    _lock: Lock
    _loop: asyncio.AbstractEventLoop | None
    _retry: asyncio.TimerHandle | None
    _changed: asyncio.Event
    _delay: int
    _reason: str
    _generation: int
    _paused: bool

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._lock = Lock()
        self._loop = None
        self._retry = None
        self._changed = asyncio.Event()
        self._delay = 1
        self._reason = ""
        self._generation = 0
        self._paused = False
        return self

    @contextmanager
    def listening(self) -> Generator[None]:
        """Include decisions received during the initial Display handshake."""
        with self._lock:
            self._loop = asyncio.get_running_loop()
        self._schedule()
        try:
            yield
        finally:
            with self._lock:
                self._loop = None
                self._reset()

    @property
    def wake(self) -> asyncio.Event:
        """Wake the single publisher for either a new choice or a due retry."""
        return self._changed

    def receive(self, choice: MeshDeclaration, reason: str) -> None:
        """Never block a Display reader on storage or an announcement."""
        with self._lock:
            if self._paused or choice.generation < self._generation:
                return
            self._generation = choice.generation
            self._reason = reason
            if self._loop is not None:
                self._loop.call_soon_threadsafe(self._schedule)

    def _schedule(self) -> None:
        with self._lock:
            if not self._reason:
                self._reset()
            elif self._loop is not None and self._retry is None:
                self._retry = self._loop.call_later(self._delay, self._due)
                self._delay = min(30, self._delay * 2)

    def _due(self) -> None:
        with self._lock:
            self._retry = None
            if self._reason:
                self._changed.set()

    def pause(self) -> None:
        """Fence an old join before suspension or filesystem access can block."""
        with self._lock:
            self._paused = True
            self._reset()

    def admit(self, choice: MeshDeclaration) -> bool:
        """Discard a superseded announcement after a slow read or shutdown."""
        with self._lock:
            if self._paused or self._loop is None or self._changed.is_set():
                return False
            self._generation = choice.generation
            if choice.action == "withdraw":
                # Withdrawals have no positive reply. A new refusal will
                # schedule another attempt at the increased delay.
                self._reason = ""
            return True

    def changed(self) -> None:
        """Give a new explicit choice precedence over any pending retry."""
        with self._lock:
            self._paused = False
            self._reset()
            self._changed.set()

    def _reset(self) -> None:
        if self._retry is not None:
            self._retry.cancel()
            self._retry = None
        self._delay = 1
        self._reason = ""

    def status(self) -> str:
        """Explain why the saved choice has not reached the Display."""
        with self._lock:
            if not self._reason:
                return ""
            return (
                f" Display refused Room introduction ({self._reason}); retrying. "
                "Check enrollment, layout and Display storage."
            )
