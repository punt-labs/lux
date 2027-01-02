"""Bound transient frame data independently of transport backpressure."""

from __future__ import annotations

import threading
from contextlib import contextmanager
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from collections.abc import Generator

# One slot per direction per peer; four per direction per Hub. The unused
# eighth of the 16/64 MiB limits stays available for control and presence.
MAX_REPLY = 7 * 1024 * 1024


@final
@dataclass(frozen=True, slots=True, eq=False)
class ReadBudget:
    """One pool per Hub per direction, with no waiting list or retained bytes."""

    _active: set[str] = field(default_factory=set[str], init=False)
    _lock: threading.Lock = field(default_factory=threading.Lock, init=False)

    @contextmanager
    def reserve(self, peer: str) -> Generator[None]:
        """Hold a slot but no lock while doing projection, I/O or decoding."""
        with self._lock:
            if peer in self._active or len(self._active) >= 4:
                raise BlockingIOError("frame buffers busy")
            self._active.add(peer)
        try:
            yield
        finally:
            with self._lock:
                self._active.remove(peer)
