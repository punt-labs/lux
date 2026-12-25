"""The frame that says what is wrong with terminals.toml."""

from __future__ import annotations

from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.pty.notice_frame import NoticeFrame

if TYPE_CHECKING:
    from punt_lux.pty.menu_clients import TerminalClients
    from punt_lux.wire.stream.launcher_requests import LauncherListing


class ProblemsFrame:
    """Show the problems on request, and keep an open frame true to the file."""

    SCENE: ClassVar[str] = "terminals-problems"

    _frame: NoticeFrame
    # None until the frame is shown, and again once the user has closed it.
    _shown: LauncherListing | None

    def __new__(cls, clients: TerminalClients) -> Self:
        self = super().__new__(cls)
        self._frame = NoticeFrame(clients, cls.SCENE)
        self._shown = None
        return self

    async def show(self, listing: LauncherListing) -> None:
        """Put ``listing``'s problems on screen.

        Raises:
            OSError: The Hub is unreachable or refused the frame.
        """
        await self._frame.show("terminals.toml", self._lines(listing))
        self._shown = listing

    async def follow(self, listing: LauncherListing) -> None:
        """Update the frame if it is open; a closed one stays closed.

        Raises:
            OSError: The Hub is unreachable or refused the query or the frame.
        """
        if self._shown is None or self._same(self._shown, listing):
            return
        if await self._frame.is_open():
            await self.show(listing)
        else:
            self._shown = None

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
        # A fixed file has no path to report, so the frame keeps the one it
        # already shows.
        path = listing.path or (self._shown.path if self._shown else "")
        return tuple(line for line in (path, *lines) if line)
