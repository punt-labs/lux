"""Exchange ephemeral Room hints. Only local placement can authorize access.

The link serializes calls per session and supplies local monotonic seconds.
Discard both objects when the authenticated connection is replaced.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from itertools import batched
from typing import Literal, Self, final

from punt_lux.wire.mesh.presence import Participant, PresenceMessage, PresenceSession

type PresenceResult = Literal["ignored", "pending", "applied", "resnapshot"]
type _View = dict[str, tuple[str, float]]
_TTL = 30.0
_LIMIT = PresenceMessage.PAGE_SIZE * PresenceMessage.MAX_PAGES


@final
class PresenceSource:
    """Number local placement changes and snapshot cuts on one outgoing link."""

    _session: PresenceSession
    _sequence: int
    _next_snapshot: float

    def __new__(cls, session: PresenceSession) -> Self:
        self = super().__new__(cls)
        self._session = session
        self._sequence = 0
        self._next_snapshot = float("-inf")
        return self

    def move(self, lifetime: str, room_id: str) -> PresenceMessage:
        """Announce a local join or move immediately."""
        message = PresenceMessage(
            self._session, self._sequence + 1, "move", (Participant(lifetime, room_id),)
        )
        self._sequence = message.sequence
        return message

    def withdraw(self, lifetime: str) -> PresenceMessage:
        """Announce a local departure immediately."""
        message = PresenceMessage(
            self._session, self._sequence + 1, "withdraw", (Participant(lifetime, ""),)
        )
        self._sequence = message.sequence
        return message

    def due(
        self, local: Mapping[str, str], *, now: float
    ) -> tuple[PresenceMessage, ...]:
        """Send on connect and every ten seconds, even without participants."""
        return self.snapshot(local, now=now) if now >= self._next_snapshot else ()

    def snapshot(
        self, local: Mapping[str, str], *, now: float
    ) -> tuple[PresenceMessage, ...]:
        """Freeze local placements for a periodic or explicitly requested refresh."""
        if len(local) > _LIMIT:
            raise ValueError("presence snapshot exceeds staging capacity")
        entries = (Participant(key, room) for key, room in sorted(local.items()))
        chunks = tuple(batched(entries, PresenceMessage.PAGE_SIZE, strict=False)) or (
            (),
        )
        messages = tuple(
            PresenceMessage(
                self._session, self._sequence + 1, "snapshot", chunk, index, len(chunks)
            )
            for index, chunk in enumerate(chunks)
        )
        self._sequence += 1
        self._next_snapshot = now + 10
        return messages


@final
@dataclass(slots=True)
class _Snapshot:
    """Stage one bounded cut without extending its lifetime on retransmission."""

    pages: int
    expires: float
    received: list[PresenceMessage] = field(default_factory=list[PresenceMessage])
    entries: _View = field(default_factory=dict[str, tuple[str, float]])

    def accept(self, message: PresenceMessage, now: float) -> PresenceResult:
        if (
            now >= self.expires
            or message.pages != self.pages
            or message.kind != "snapshot"
        ):
            return "resnapshot"
        if message.page < len(self.received):
            return "ignored" if self.received[message.page] == message else "resnapshot"
        if message.page != len(self.received):
            return "resnapshot"
        return self._append(message)

    def _append(self, message: PresenceMessage) -> PresenceResult:
        for entry in message.participants:
            if entry.lifetime in self.entries:
                return "resnapshot"
            self.entries[entry.lifetime] = (entry.room_id, self.expires)
        self.received.append(message)
        return "applied" if len(self.received) == self.pages else "pending"


@final
class PeerPresence:
    """Present one remote store's observations without changing membership."""

    _session: PresenceSession
    _highest: int
    _state: Literal["waiting", "current", "closed"]
    _pending: _Snapshot | None
    _visible: _View

    def __new__(cls, session: PresenceSession) -> Self:
        self = super().__new__(cls)
        self._session = session
        self._highest = 0
        self._state = "waiting"
        self._pending = None
        self._visible = {}
        return self

    def disconnect(self) -> None:
        """Permanently retire this session, including all staged pages."""
        self._state = "closed"
        self._pending = None
        self._visible.clear()

    def members(self, *, now: float) -> dict[str, str]:
        """Return an independent display-only lifetime-to-Room map."""
        self._expire(now)
        return {key: room for key, (room, _) in self._visible.items()}

    def published(self) -> tuple[tuple[str, str, float], ...]:
        """Copy a completed view with each participant's own expiry for readers."""
        return tuple(
            (key, room, expires) for key, (room, expires) in self._visible.items()
        )

    def _expire(self, now: float) -> None:
        self._visible = {k: v for k, v in self._visible.items() if v[1] > now}

    def receive(self, message: PresenceMessage, *, now: float) -> PresenceResult:
        """Request a new snapshot on loss or a change overtaking a partial cut."""
        if self._state == "closed" or message.session != self._session:
            return "ignored"
        if message.sequence < self._highest:
            return "ignored"
        if message.sequence == self._highest:
            return self._page(message, now)
        contiguous = message.sequence == self._highest + 1
        self._highest = message.sequence
        if message.kind == "snapshot":
            self._state = "waiting"
            self._pending = _Snapshot(message.pages, now + _TTL)
            return self._page(message, now)
        if not contiguous or self._state != "current":
            return self._lost()
        return self._change(message, now)

    def _page(self, message: PresenceMessage, now: float) -> PresenceResult:
        pending = self._pending
        if pending is None:
            return "ignored"
        result = pending.accept(message, now)
        if result == "resnapshot":
            return self._lost()
        if result == "applied":
            self._visible = pending.entries
            self._pending = None
            self._state = "current"
        return result

    def _change(self, message: PresenceMessage, now: float) -> PresenceResult:
        (entry,) = message.participants
        if message.kind == "withdraw":
            self._visible.pop(entry.lifetime, None)
        else:
            if len(self._visible) >= _LIMIT:
                self._expire(now)
            if len(self._visible) >= _LIMIT and entry.lifetime not in self._visible:
                return self._lost()
            self._visible[entry.lifetime] = (entry.room_id, now + _TTL)
        return "applied"

    def _lost(self) -> Literal["resnapshot"]:
        self._pending = None
        self._visible.clear()
        self._state = "waiting"
        return "resnapshot"
