"""Which launch each retry token started, and which shell it left running."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from punt_lux.pty.launch_record import LaunchRecord
from punt_lux.pty.new_tokens import NewTokens
from punt_lux.pty.session_refusal import SessionError, SessionRejectedError

if TYPE_CHECKING:
    from collections.abc import Iterable, Mapping

    from punt_lux.pty.live_sessions import LiveSessions
    from punt_lux.pty.process_retirement import ProcessRetirement
    from punt_lux.pty.record_fields import RecordFields
    from punt_lux.pty.token_admission import Admission
    from punt_lux.wire.stream.new_request import NewRequest


class TokenLedger:
    """Answer a retried ``new`` from the token memory or from the shells still held.

    The memory forgets old launches; the launch record keeps the token of every
    shell the daemon still owns. A retry is answered from the memory first, and
    from the record when the memory has dropped the token but its shell runs.
    """

    _tokens: NewTokens
    _record: LaunchRecord

    def __new__(cls, cap: int) -> Self:
        self = super().__new__(cls)
        self._tokens = NewTokens(cap)
        self._record = LaunchRecord()
        return self

    def record(self) -> dict[str, object]:
        """Return the memory and the record for a hand-over."""
        return {"tokens": self._tokens.record(), "launches": self._record.record()}

    def resume(self, fields: RecordFields) -> None:
        """Take back what was known of each token before this code started."""
        self._tokens.resume(fields.children("tokens"))
        self._record.resume(fields.children("launches"))

    def repeat(
        self, request: NewRequest, live: LiveSessions, pending: ProcessRetirement
    ) -> dict[str, object] | None:
        """Return the terminal ``request``'s token already started, if it did.

        Raises:
            SessionRejectedError: The token started a different request, or a
                process that never became a recorded session.
            SessionRejectedError: The token's process cannot be ended.
            SessionError: The token's shell is still being ended; retry once it is
                gone, because starting another now would leave two running.
        """
        original = self._tokens.repeat(request)
        name = (
            str(original["session"]) if original else self._record.session_of(request)
        )
        if name is not None and name in live:
            return live.get(name).describe()
        if name is not None and pending.contains(name):
            raise self._unfinished(request.token, name, pending)
        return original

    def _unfinished(
        self, token: str, name: str, pending: ProcessRetirement
    ) -> SessionRejectedError | SessionError:
        """Return why ``token`` cannot start another shell while ``name`` is held.

        A process that never became a session, or whose ending has raised, may
        never end: the answer is final. One that is ending normally ends soon:
        the answer is to retry.
        """
        if pending.failed(name):
            return SessionRejectedError(
                f"token {token!r} started process {name} that cannot be ended; "
                "use a new token after it is cleared"
            )
        if self._record.left_behind(name):
            return SessionRejectedError(
                f"token {token!r} started process {name} whose session was never "
                "recorded; use a new token"
            )
        return SessionError(f"token {token!r}'s shell is still being ended")

    def admit(self, request: NewRequest) -> Admission:
        """Remember a launch under ``request``'s token before it forks."""
        return self._tokens.admit(request)

    def remember(
        self,
        name: str,
        request: NewRequest,
        held: Iterable[str],
        *,
        left_behind: bool = False,
    ) -> None:
        """Record which token started ``name``; forget sessions no longer held."""
        self._record.remember(name, request, held, left_behind=left_behind)

    def forget_unheld(self, held: Iterable[str]) -> None:
        """Forget the tokens of shells the daemon no longer holds."""
        self._record.forget_unheld(held)

    def log_survivors(self, survivors: Mapping[str, int]) -> None:
        """Log each surviving shell (session name to pid) with its token."""
        self._record.log_survivors(survivors)
