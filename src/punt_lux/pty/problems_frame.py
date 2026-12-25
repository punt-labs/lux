"""The frame that says what is wrong with terminals.toml."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.pty.daemon_exchange import SessionRefusedError
from punt_lux.pty.notice_frame import NoticeFrame
from punt_lux.pty.service_failure import ServiceFailure
from punt_lux.wire.stream.launcher_requests import LauncherListing

if TYPE_CHECKING:
    from collections.abc import Awaitable, Callable

    from punt_lux.pty.menu_clients import TerminalClients


class ProblemsFrame:
    """Show the problems on request, and keep an open frame true to the file."""

    SCENE: ClassVar[str] = "terminals-problems"

    _frame: NoticeFrame
    # None while nothing this helper knows of is on screen.
    _shown: LauncherListing | None
    # A frame an earlier helper opened may still be up until the first follow.
    _has_looked: bool

    def __new__(cls, clients: TerminalClients) -> Self:
        self = super().__new__(cls)
        self._frame = NoticeFrame(clients, cls.SCENE)
        self._shown = None
        self._has_looked = False
        return self

    async def open(self, fetch: Callable[[], Awaitable[LauncherListing]]) -> None:
        """Show what ``fetch`` returns, or that the problems could not be read.

        Raises:
            OSError: The daemon or the Hub is unreachable.
            SessionRefusedError: The daemon refused to list.
            ValueError: The daemon's list could not be read.
        """
        try:
            listing = await fetch()
        except (OSError, SessionRefusedError, ValueError) as failure:
            lines = (
                f"The problems could not be read: {ServiceFailure(failure).reason}.",
                "Run lux terminal status to check it, then try again.",
            )
            await self._frame.answer("terminals.toml", lines)
            # What is on screen, so the next list read replaces it.
            self._shown = LauncherListing((), problems=lines)
            raise
        await self._frame.answer("terminals.toml", self._lines(listing))
        self._shown = listing

    async def follow(self, listing: LauncherListing) -> None:
        """Update the frame if it is open; a closed one stays closed.

        Raises:
            OSError: The Hub is unreachable or refused the query or the frame.
        """
        if self._has_looked and (
            self._shown is None or self._same(self._shown, listing)
        ):
            return
        if await self._frame.is_open():
            await self._frame.show("terminals.toml", self._lines(listing))
            self._shown = listing
        else:
            self._shown = None
        self._has_looked = True

    @staticmethod
    def _same(left: LauncherListing, right: LauncherListing) -> bool:
        return (left.problem_count, left.problems) == (
            right.problem_count,
            right.problems,
        )

    def _lines(self, listing: LauncherListing) -> tuple[str, ...]:
        lines = list(listing.problems)
        if more := listing.problem_count - len(lines):
            lines.append(f"and {more} more")
        if not listing.problem_count:
            lines = ["No problems now. The Terminals menu is up to date."]
        # A failed read, or a reply with no room for it, has no path: keep the
        # one the frame already shows.
        path = listing.path or (self._shown.path if self._shown else "")
        return tuple(line for line in (path, *lines) if line)
