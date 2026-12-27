"""The daemon's memory of retry tokens: one entry per launch it admitted.

A caller whose `new` ended with an unknown outcome retries with the same token.
The memory is what turns that retry into the original terminal instead of a
second shell. It holds the most recent launches and is lost when the daemon
restarts, which ends every shell it can.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import TYPE_CHECKING, Self

from punt_lux.pty.request_shape import RequestShape
from punt_lux.pty.session_refusal import SessionRejectedError
from punt_lux.pty.token_admission import Admission, NoAdmission

if TYPE_CHECKING:
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.wire.stream.new_request import NewRequest

logger = logging.getLogger(__name__)


class TokenEntry:
    """What the memory holds for one token: the process, and its session once known."""

    _shape: RequestShape
    _pid: int | None  # absent until the process forks
    _identity: dict[str, object] | None  # absent until the session is recorded

    def __new__(cls, shape: RequestShape) -> Self:
        self = super().__new__(cls)
        self._shape = shape
        self._pid, self._identity = None, None
        return self

    def answer(self, token: str, shape: RequestShape) -> dict[str, object]:
        """Return the session this token's launch became, for a repeat of it.

        Raises:
            SessionRejectedError: ``shape`` differs from the original request, or
                the launch's process never became a recorded session.
        """
        shape.require_repeat_of(self._shape)
        if self._identity is None:
            raise SessionRejectedError(
                f"token {token!r} already started process {self._pid} whose session "
                "was never recorded; run ls, then check that process"
            )
        return dict(self._identity)

    def record(self) -> dict[str, object]:
        """Return the entry for a hand-over."""
        return {
            "shape": self._shape.record(),
            "pid": [] if self._pid is None else [self._pid],
            "identity": [] if self._identity is None else [self._identity],
        }

    @classmethod
    def from_record(cls, fields: RecordFields) -> Self:
        """Take back the entry a hand-over record holds."""
        self = cls(RequestShape.from_record(fields.child("shape")))
        self._pid = next(iter(fields.integers("pid")), None)
        identity = fields.children("identity")
        self._identity = identity[0].plain() if identity else None
        return self

    def forked(self, pid: int) -> None:
        self._pid = pid

    def bind(self, identity: dict[str, object]) -> None:
        self._identity = identity


class NewTokens:
    """The last ``cap`` admitted launches, oldest first."""

    _cap: int
    _entries: dict[str, TokenEntry]

    def __new__(cls, cap: int = 256) -> Self:
        if cap < 1:
            raise ValueError("token memory must hold at least one entry")
        self = super().__new__(cls)
        self._cap = cap
        self._entries = {}
        return self

    def record(self) -> list[dict[str, object]]:
        """Return the memory for a hand-over, oldest first."""
        return [
            {"token": token, **entry.record()} for token, entry in self._entries.items()
        ]

    def resume(self, entries: tuple[RecordFields, ...]) -> None:
        """Take back the launches remembered before this code started."""
        self._entries = {e.text("token"): TokenEntry.from_record(e) for e in entries}

    def repeat(self, request: NewRequest) -> dict[str, object] | None:
        """Return the terminal ``token`` already started, or ``None`` if none did.

        A repeat changes nothing in the memory, so it never ages an entry.

        Raises:
            SessionRejectedError: ``token`` started a different request, or a
                process whose session was never recorded, so it may still run.
        """
        entry = self._entries.get(request.token)
        if entry is None:
            return None
        return entry.answer(request.token, RequestShape.of(request))

    def admit(self, request: NewRequest) -> Admission:
        """Remember a launch under ``token``, dropping the oldest past the bound.

        Raises:
            SessionRejectedError: ``token`` already started a launch, so a second
                one would start a second shell. A caller answers a repeat first.
        """
        token = request.token
        if not token:
            return NoAdmission()
        if token in self._entries:
            raise SessionRejectedError(f"token {token!r} already started a launch")
        entry = TokenEntry(RequestShape.of(request))
        self._entries[token] = entry
        return LaunchAdmission(self, token, entry, self._drop_past_the_bound())

    def _drop_past_the_bound(self) -> tuple[str, TokenEntry] | None:
        """Drop and return the oldest entry when the memory is over its bound."""
        if len(self._entries) <= self._cap:
            return None
        oldest = next(iter(self._entries))
        return oldest, self._entries.pop(oldest)

    def withdraw(self, token: str, dropped: tuple[str, TokenEntry] | None) -> None:
        """Remove ``token``'s entry; restore the oldest entry its admission dropped."""
        del self._entries[token]
        if dropped is not None:
            self._entries = {dropped[0]: dropped[1], **self._entries}


class LaunchAdmission:
    """The claim a real token's launch holds until it ends."""

    _memory: NewTokens
    _token: str
    _entry: TokenEntry
    _dropped: tuple[str, TokenEntry] | None

    def __new__(
        cls,
        memory: NewTokens,
        token: str,
        entry: TokenEntry,
        dropped: tuple[str, TokenEntry] | None,
    ) -> Self:
        self = super().__new__(cls)
        self._memory, self._token = memory, token
        self._entry, self._dropped = entry, dropped
        return self

    def forked(self, pid: int) -> None:
        """Log the fork, so a process whose session is never recorded is findable."""
        self._entry.forked(pid)
        logger.info(
            "terminal launch: token %s forked pid %d at %s",
            self._token,
            pid,
            datetime.now(UTC).isoformat(),
        )

    def bind(self, identity: dict[str, object]) -> None:
        self._entry.bind(identity)

    def rollback(self) -> None:
        self._memory.withdraw(self._token, self._dropped)
