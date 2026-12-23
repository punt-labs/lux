"""Coalesce scene changes behind one socket writer token."""

from __future__ import annotations

import threading
from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.wire.model.messages.scene_notice import SceneNotice, SceneRemoved

__all__ = ["SceneOutbox"]


@final
class SceneOutbox:
    """Keep the last transition per scene while a socket write is pending."""

    __slots__ = ("_lock", "_pending")
    _lock: threading.Lock
    _pending: dict[str, SceneNotice | SceneRemoved]

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._lock = threading.Lock()
        self._pending = {}
        return self

    def offer(self, notice: SceneNotice | SceneRemoved) -> bool:
        """Return true only to the producer responsible for scheduling a write."""
        with self._lock:
            schedule = not self._pending
            self._pending[notice.scene_id] = notice
            return schedule

    def take(self) -> tuple[SceneNotice | SceneRemoved, ...]:
        """Detach one batch before sending so producers can schedule the next."""
        with self._lock:
            batch = self._pending
            self._pending = {}
        return tuple(batch.values())
