"""The daemon's memory of retry tokens: one entry per launch it admitted.

A caller whose `new` ended with an unknown outcome retries with the same token.
The memory is what turns that retry into the original terminal instead of a
second shell. It holds the most recent launches and is lost when the daemon
restarts, which ends every shell it can.
"""

from __future__ import annotations

import logging
from datetime import UTC, datetime
from typing import Self

from punt_lux.pty.session_refusal import SessionRejectedError
from punt_lux.pty.token_admission import Admission, NoAdmission

logger = logging.getLogger(__name__)


class TokenEntry:
    """What the memory holds for one token: the process, and its session once known."""

    _pid: int | None  # absent until the process forks
    _identity: dict[str, object] | None  # absent until the session is recorded

    def __new__(cls) -> Self:
        self = super().__new__(cls)
        self._pid, self._identity = None, None
        return self

    @property
    def pid(self) -> int | None:
        return self._pid

    @property
    def identity(self) -> dict[str, object] | None:
        return self._identity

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

    def repeat(self, token: str) -> dict[str, object] | None:
        """Return the terminal ``token`` already started, or ``None`` if none did.

        A repeat changes nothing in the memory, so it never ages an entry.

        Raises:
            SessionRejectedError: ``token`` started a process whose session was
                never recorded, so it may still be running.
        """
        entry = self._entries.get(token)
        if entry is None:
            return None
        if entry.identity is None:
            raise SessionRejectedError(
                f"token {token!r} already started process {entry.pid} whose session "
                "was never recorded; run ls, then check that process"
            )
        return dict(entry.identity)

    def admit(self, token: str) -> Admission:
        """Remember a launch under ``token``, dropping the oldest past the bound."""
        if not token:
            return NoAdmission()
        entry = TokenEntry()
        self._entries[token] = entry
        dropped = None
        if len(self._entries) > self._cap:
            oldest = next(iter(self._entries))
            dropped = (oldest, self._entries.pop(oldest))
        return LaunchAdmission(self, token, entry, dropped)

    def token_of(self, pid: int) -> str:
        """Return the token that started process ``pid``, or empty if none did."""
        for token, entry in self._entries.items():
            if entry.pid == pid:
                return token
        return ""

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
