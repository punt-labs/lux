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
from punt_lux.pty.terminal_start import TerminalStart
from punt_lux.wire.operations import OpError
from punt_lux.wire.stream.launcher_callback import LauncherCallback
from punt_lux.wire.stream.launcher_requests import LauncherListing, LauncherListRequest
from punt_lux.wire.stream.menu_name import MenuName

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
    _PROBLEMS_ID: ClassVar[str] = ProblemsFrame.SCENE
    # The Lux modifier plus Return, which the Display spells for its platform.
    _SHORTCUT: ClassVar[str] = "Mod+Return"

    _clients: TerminalClients
    _daemon: DaemonExchange
    _stale: asyncio.Event
    _is_connected: bool
    _registered: dict[str, str]  # callback id to the label shown on failure
    _problems: ProblemsFrame
    _terminals: TerminalStart

    def __new__(cls, clients: TerminalClients, daemon: DaemonExchange) -> Self:
        self = super().__new__(cls)
        self._clients, self._daemon = clients, daemon
        self._stale = asyncio.Event()
        self._is_connected = False
        self._registered = {}
        self._problems = ProblemsFrame(clients)
        self._terminals = TerminalStart(clients, daemon)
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

        No entry carries a frame id: the display would raise that frame on every
        click, showing an old notice for a click that may start a terminal.

        Raises:
            OSError: The Hub or the daemon could not be reached.
            MenuRefusedError: The Hub refused an entry.
            SessionRefusedError: The daemon refused to list.
            ValueError: The daemon's list could not be read.
        """
        callbacks = self._clients.client().callback
        self._require(
            await callbacks.register(
                LauncherCallback().callback_id,
                "New terminal",
                shortcut=self._SHORTCUT,
                leading=True,
            )
        )
        listing = await self._listing()
        listed = self._items(listing)
        for gone in self._registered.keys() - listed.keys():
            self._require(await callbacks.unregister(gone))
            self._registered.pop(gone, None)
        for entry, (label, folder, project) in listed.items():
            # Noted first: a register that fails late may still have landed.
            self._registered[entry] = label
            if project:
                self._require(await callbacks.register(entry, label, project=project))
            elif folder:
                self._require(await callbacks.register(entry, label, folder=folder))
            else:
                self._require(await callbacks.register(entry, label))
        await self._problems.follow(listing)

    @classmethod
    def _items(cls, listing: LauncherListing) -> dict[str, tuple[str, str, str]]:
        listed: dict[str, tuple[str, str, str]] = {}
        first_added = len(listing.names) - listing.added_count
        for index, name in enumerate(listing.names):
            entry = LauncherCallback(listing.key(index)).callback_id
            label = cls._added_label(name) if index >= first_added else name
            listed[entry] = label, listing.folder(index), listing.project(index)
        if count := listing.problem_count:
            noun = "problem" if count == 1 else "problems"
            listed[cls._PROBLEMS_ID] = f"terminals.toml: {count} {noun}", "", ""
        return listed

    async def clicked(self, callback: str) -> None:
        """Start a new terminal for each click, or show the file's problems.

        A start that failed, or may have, is shown in a frame and then raised.

        Raises:
            OSError: The daemon is unreachable, hung up or did not answer in time.
            SessionRefusedError: The daemon refused (the limit is reached, or the
                launcher is gone) or answered nonsense.
        """
        if callback == self._PROBLEMS_ID:
            await self._problems.open(self._listing)
            return
        if not LauncherCallback.owns(callback):
            return
        key = LauncherCallback.parse(callback).launcher
        await self._terminals.start(key, self._registered.get(callback, ""))

    async def _listing(self) -> LauncherListing:
        reply = await asyncio.to_thread(self._daemon.ask, LauncherListRequest(2))
        return LauncherListing.from_result(reply.result)

    @staticmethod
    def _added_label(name: str) -> str:
        """Mark ``name`` as added, cut so the mark fits the label limit."""
        mark = " (added)"
        room = MenuName.MAX_LENGTH - len(mark)
        return (name if len(name) <= room else f"{name[: room - 1]}\u2026") + mark

    @classmethod
    def _pacing(cls) -> RetryPacing:
        return RetryPacing(cls.FIRST_DELAY_S, cls.CAP_S, cls.REPEAT_EVERY)

    @staticmethod
    def _require(result: object) -> None:
        if isinstance(result, OpError):
            raise MenuRefusedError(result.reason)
