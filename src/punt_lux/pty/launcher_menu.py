"""The Terminals menu entries: New terminal, then one for each launcher."""

from __future__ import annotations

import asyncio
import contextlib
import logging
from typing import TYPE_CHECKING, ClassVar, Self

from punt_lux.kernel.peer_text import PeerText
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.pty.daemon_exchange import DaemonExchange, SessionRefusedError
from punt_lux.pty.problems_frame import ProblemsFrame
from punt_lux.pty.retry_pacing import RetryPacing
from punt_lux.wire.operations import OpError
from punt_lux.wire.stream.launcher_requests import LauncherListing, LauncherListRequest
from punt_lux.wire.stream.new_request import NewRequest

if TYPE_CHECKING:
    from punt_lux.pty.menu_clients import TerminalClients

logger = logging.getLogger(__name__)


class MenuRefusedError(RuntimeError):
    """The Hub refused a menu entry."""


class LauncherMenu:
    """Keep the menu entries equal to the daemon's list and act on a click.

    Each entry's callback id ties its registration to its clicks. Entries are
    registered on every Hub handshake and every change of the list, and retried
    until the Hub takes them. The window of each new terminal is the keeper's to
    show, not an entry's. While the file has problems, one more entry counts
    them and opens the frame that lists them.
    """

    FIRST_DELAY_S: ClassVar[float] = 0.5
    CAP_S: ClassVar[float] = 30.0
    REPEAT_EVERY: ClassVar[int] = 10  # attempts between reminders once capped
    _SHELL_ID: ClassVar[str] = "terminal"
    _LAUNCHER_PREFIX: ClassVar[str] = "launcher:"  # so no name can replace it
    _PROBLEMS_ID: ClassVar[str] = ProblemsFrame.SCENE
    # The Lux modifier plus Return, which the Display spells for its platform.
    _SHORTCUT: ClassVar[str] = "Mod+Return"

    _clients: TerminalClients
    _daemon: DaemonExchange
    _stale: asyncio.Event
    _is_connected: bool
    _registered: set[str]  # entries after New terminal the Hub may be holding
    _problems: ProblemsFrame

    def __new__(cls, clients: TerminalClients, daemon: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._clients, self._daemon = clients, daemon
        self._stale = asyncio.Event()
        self._is_connected = False
        self._registered = set()
        self._problems = ProblemsFrame(clients)
        return self

    def connected(self) -> None:
        """Register afresh: a Hub that was just joined holds no entries."""
        self._is_connected = True
        self._registered.clear()
        self._stale.set()

    def disconnected(self) -> None:
        """Register nothing until the next handshake."""
        self._is_connected = False

    def refresh(self) -> None:
        """Register again at the next opportunity: the list may have changed."""
        self._stale.set()

    async def serve(self) -> None:
        """Publish whenever asked, retrying a failure at a capped back-off."""
        pacing = self._pacing()
        wait: float | None = None  # no timeout while nothing is owed
        while True:
            with contextlib.suppress(TimeoutError):
                await asyncio.wait_for(self._stale.wait(), wait)
            self._stale.clear()
            if not self._is_connected:
                wait = None
                continue
            try:
                await self.publish()
            except ProgrammerError:
                raise
            except Exception as error:  # every failure is retried
                pause = pacing.refused()
                wait = pause.delay
                if pause.log:
                    logger.warning(
                        "Terminal menu not registered after %d attempts; "
                        "retrying every %.0fs: %s",
                        pause.attempt,
                        pause.next_delay,
                        PeerText(str(error)).logged(),
                        exc_info=not isinstance(
                            error, (OSError, MenuRefusedError, SessionRefusedError)
                        ),
                    )
            else:
                pacing, wait = self._pacing(), None

    async def publish(self) -> None:
        """Make the entries New terminal and the listed launchers; start none.

        No entry carries a frame id: a frame id would make the display raise an
        existing frame locally, and a repeat click would never reach here.

        Raises:
            OSError: The Hub or the daemon could not be reached.
            MenuRefusedError: The Hub refused an entry.
            SessionRefusedError: The daemon refused to list.
            ValueError: The daemon's list could not be read.
        """
        callbacks = self._clients.client().callback
        self._require(
            await callbacks.register(
                self._SHELL_ID, "New terminal", shortcut=self._SHORTCUT, leading=True
            )
        )
        listing = await self._listing()
        listed = {self._LAUNCHER_PREFIX + name: name for name in listing.names}
        if count := listing.problem_count:
            noun = "problem" if count == 1 else "problems"
            listed[self._PROBLEMS_ID] = f"terminals.toml: {count} {noun}"
        for gone in self._registered - listed.keys():
            self._require(await callbacks.unregister(gone))
            self._registered.discard(gone)
        for entry, label in listed.items():
            # Noted first: a register that fails late may still have landed.
            self._registered.add(entry)
            self._require(await callbacks.register(entry, label))
        await self._problems.follow(listing)

    async def clicked(self, callback: str) -> None:
        """Start a new terminal for each click, or show the file's problems.

        Raises:
            OSError: The daemon is unreachable, hung up or did not answer in time.
            SessionRefusedError: The daemon refused (the limit is reached, or the
                launcher is gone) or answered nonsense.
        """
        if callback == self._PROBLEMS_ID:
            await self._problems.show(await self._listing())
            return
        if callback == self._SHELL_ID:
            launcher = ""
        elif callback.startswith(self._LAUNCHER_PREFIX):
            launcher = callback.removeprefix(self._LAUNCHER_PREFIX)
        else:
            return
        request = NewRequest(2, launcher=launcher)
        reply = await asyncio.to_thread(self._daemon.ask, request)
        session = reply.result.get("session")
        if not isinstance(session, str) or not session:
            raise SessionRefusedError("luxd-pty answered new without a session")
        logger.info("Terminal %s started", session)

    async def _listing(self) -> LauncherListing:
        reply = await asyncio.to_thread(self._daemon.ask, LauncherListRequest(2))
        return LauncherListing.from_result(reply.result)

    @classmethod
    def _pacing(cls) -> RetryPacing:
        return RetryPacing(cls.FIRST_DELAY_S, cls.CAP_S, cls.REPEAT_EVERY)

    @staticmethod
    def _require(result: object) -> None:
        if isinstance(result, OpError):
            raise MenuRefusedError(result.reason)
