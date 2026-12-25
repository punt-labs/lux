"""The frame that says why a click started no terminal, or may not have."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.pty.daemon_exchange import DaemonUnreachableError, SessionRefusedError
from punt_lux.pty.notice_frame import NoticeFrame

if TYPE_CHECKING:
    from punt_lux.pty.menu_clients import TerminalClients


class RefusalFrame:
    """Turn a failed start into what happened and what to do."""

    SCENE: ClassVar[str] = "terminals-refused"
    _NOT_STARTED: ClassVar[str] = "Terminal not started"
    _UNSURE: ClassVar[str] = "Terminal may not have started"
    _LOOK: ClassVar[str] = "Look for its terminal before trying again."

    _frame: NoticeFrame

    def __new__(cls, clients: TerminalClients) -> Self:
        self = super().__new__(cls)
        self._frame = NoticeFrame(clients, cls.SCENE)
        return self

    async def show(self, launcher: str, failure: SessionRefusedError | OSError) -> None:
        """Say why ``launcher`` started nothing; empty means New terminal.

        Raises:
            OSError: The Hub is unreachable or refused the frame.
        """
        what = launcher or "New terminal"
        if isinstance(failure, SessionRefusedError):
            title, lines = self._refused(what, failure, listed=bool(launcher))
        elif isinstance(failure, DaemonUnreachableError):
            title = self._NOT_STARTED
            lines = (
                f"{what} did not start: the terminal service cannot be reached.",
                "Run lux terminal status to check it, then try again.",
            )
        else:  # sent, and no answer came back
            title = self._UNSURE
            reason = (
                "did not answer in time"
                if isinstance(failure, TimeoutError)
                else "closed the connection"
            )
            lines = (
                f"{what} may not have started: the terminal service {reason}.",
                self._LOOK,
            )
        await self._frame.show(title, lines)

    def _refused(
        self, what: str, refusal: SessionRefusedError, *, listed: bool
    ) -> tuple[str, tuple[str, ...]]:
        """Return the title and lines for the daemon's own answer."""
        if refusal.code == "fault":  # the daemon cannot say whether it ran
            return self._UNSURE, (
                f"{what} may not have started: {refusal}.",
                self._LOOK,
            )
        if refusal.code == "not_found" and listed:
            return self._NOT_STARTED, (
                f"{what} is no longer in terminals.toml.",
                "Pick another entry, or add it back to the file.",
            )
        return self._NOT_STARTED, (f"{what} did not start: {refusal}.",)
