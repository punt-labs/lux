"""AcceptLedger -- the frames written to a dial that the display has not answered."""

from __future__ import annotations

import math
import time
from collections import deque
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.reply_waiters import ReplyOutOfOrderError
from punt_lux.wire.model import SceneMessage
from punt_lux.wire.model.ids import SceneId

if TYPE_CHECKING:
    from punt_lux.wire.model import Message

__all__ = ["MAX_UNACCEPTED", "AcceptLedger", "Unaccepted"]

# How many frames may be written to one dial before the display has accepted any more.
# A bound on memory and on how far the Hub runs ahead of a slow reader.
MAX_UNACCEPTED = 64


@final
@dataclass(frozen=True, slots=True)
class Unaccepted:
    """One frame written and not yet answered: its number, kind and scene."""

    seq: int
    kind: str
    scene_id: SceneId | None  # PY-TS-14 OK: only a scene frame names a scene
    # The entry is made as the last byte goes out, so this is when the write ended.
    written_at: float = field(default_factory=lambda: time.monotonic(), compare=False)

    @classmethod
    def of(cls, seq: int, msg: Message) -> Self:
        """Return the entry for ``msg`` written as frame ``seq``."""
        scene_id = SceneId(msg.id) if isinstance(msg, SceneMessage) else None
        return cls(seq=seq, kind=msg.type, scene_id=scene_id)

    @classmethod
    def connect(cls) -> Self:
        """Return the entry for the handshake's Connect, which was frame 1."""
        return cls(seq=1, kind="connect", scene_id=None)


@final
class AcceptLedger:
    """The unanswered frames of one dial, in the order they were written.

    It owns no lock: the :class:`~punt_lux.hub.reply_sink.ReplySink` that holds it
    takes its own around every call.
    """

    _entries: deque[Unaccepted]
    _owed_since: float  # when the head was written; -inf while nothing is owed
    __slots__ = ("_entries", "_owed_since")

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._entries = deque()
        self._owed_since = -math.inf
        return self

    def __len__(self) -> int:
        return len(self._entries)

    @property
    def has_room(self) -> bool:
        """Whether another frame may be written before the display answers some."""
        return len(self._entries) < MAX_UNACCEPTED

    @property
    def owed_since(self) -> float:
        """When the oldest unanswered frame was written; safe to read unlocked."""
        return self._owed_since

    def enter(self, entry: Unaccepted) -> None:
        """Record a frame written to the display, in write order."""
        self._entries.append(entry)
        self._redate()

    def accept(self, seq: int) -> Unaccepted:
        """Remove and return the head, which ``seq`` must name.

        The display reads in order, so an accept for any other frame is a stream
        that skewed; the head stays, so the record of what was owed is kept.
        """
        if not self._entries:
            msg = f"accept for frame {seq} arrived when none was owed"
            raise ReplyOutOfOrderError(msg)
        head = self._entries[0]
        if head.seq != seq:
            msg = f"accept for frame {seq} arrived where frame {head.seq} was owed"
            raise ReplyOutOfOrderError(msg)
        self._entries.popleft()
        self._redate()
        return head

    def reject(self, seq: int) -> Unaccepted:
        """Remove and return the frame ``seq`` names, wherever it stands."""
        for entry in self._entries:
            if entry.seq == seq:
                self._entries.remove(entry)
                self._redate()
                return entry
        msg = f"rejection of frame {seq} arrived when none was owed"
        raise ReplyOutOfOrderError(msg)

    def scene_ids(self) -> tuple[SceneId, ...]:
        """Return the scenes among the unanswered frames, in write order."""
        return tuple(e.scene_id for e in self._entries if e.scene_id is not None)

    def clear(self) -> None:
        """Forget every entry."""
        self._entries.clear()
        self._redate()

    def _redate(self) -> None:
        entries = self._entries
        self._owed_since = entries[0].written_at if entries else -math.inf
