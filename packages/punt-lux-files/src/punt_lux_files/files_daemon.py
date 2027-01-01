"""Serve one menu entry per enabled checkout, and every click in its frame."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from functools import partial
from typing import TYPE_CHECKING, Self, final

from punt_lux.client.end_server import EndServer
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.frame_generation import FrameGeneration
from punt_lux.wire.model.terminal_origin import TerminalOrigin

from .click_queue import ClickQueue
from .files_hub import FilesHub, HubRefusedError
from .menu_roots import MenuRoots
from .open_refused import OpenRefusedError
from .open_service import OpenService
from .press import Press
from .repository_browser import RepositoryBrowser
from .repository_discovery import RepositoryDiscovery
from .topics import Topic
from .trouble_log import TroubleLog

if TYPE_CHECKING:
    from .checkout_entry import CheckoutEntry
    from .open_target import Arrival, Landing, OpenTarget

__all__ = ["FilesDaemon"]

logger = logging.getLogger(__name__)

_POLL_SECONDS = 2.0


@dataclass(slots=True)
class _MenuEntry:
    """Keep a confirmed frame's menu details while registration catches up."""

    _label: str
    _removable: bool
    _registered: bool = field(default=False, init=False)

    @property
    def pending(self) -> bool:
        """Whether the Hub still owes confirmation of this entry."""
        return not self._registered

    def matches(self, label: str, browser: RepositoryBrowser) -> bool:
        """Check whether the title and Remove button still match the frame."""
        return self._label == label and self._removable == browser.is_removable

    async def register(self, hub: FilesHub, scene_id: str) -> None:
        """Retry only the idempotent callback registration, never the open."""
        if self.pending:
            await hub.register(scene_id, self._label)
            self._registered = True


@final
class FilesDaemon:
    """One connection to the Hub, routing each click to its checkout's browser.

    All work runs on one queue: clicks are handled in order, and a slow file
    read never holds up the connection.
    """

    _roots: MenuRoots
    _hub: FilesHub
    _discovery: RepositoryDiscovery
    _queue: ClickQueue
    _browsers: dict[str, RepositoryBrowser]  # by scene id
    _entries: dict[str, _MenuEntry]
    _opening: OpenService
    _is_serving: bool  # the Hub knows this daemon opens paths
    _listening: TroubleLog
    _offering: TroubleLog
    _syncing: TroubleLog
    _failing: dict[str, TroubleLog]  # by scene id
    __slots__ = (
        "_browsers",
        "_discovery",
        "_entries",
        "_failing",
        "_hub",
        "_is_serving",
        "_listening",
        "_offering",
        "_opening",
        "_queue",
        "_roots",
        "_syncing",
    )

    def __new__(cls, home: LuxHome) -> Self:
        """Browse the checkouts listed under ``home``."""
        self = super().__new__(cls)
        checkouts = EnabledCheckouts(home)
        self._roots = MenuRoots(checkouts, home)
        self._hub = FilesHub(EndServer(self._ended))
        self._discovery = RepositoryDiscovery(self._hub, checkouts)
        self._queue = ClickQueue()
        self._opening = OpenService(self._queue, self._open)
        self._is_serving = False
        self._browsers, self._entries = {}, {}
        self._listening = TroubleLog(logger, "Listening failed")
        self._offering = TroubleLog(logger, "Opening paths is not offered")
        self._syncing = TroubleLog(logger, "Menu and frames not up to date")
        self._failing = {}
        return self

    async def serve(self) -> None:
        """Run until cancelled; the Hub being away never ends it."""
        tasks = [
            asyncio.create_task(self._queue.serve()),
            asyncio.create_task(self._listen()),
            asyncio.create_task(self._watch()),
        ]
        try:
            done, _ = await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
            for task in done:
                task.result()
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)

    async def _listen(self) -> None:
        while True:
            try:
                listener = self._hub.listener(
                    self._clicked,
                    self._published,
                    self._connected,
                    self._opening.serve,
                )
                await listener.listen()
            except ProgrammerError:
                raise
            except OSError:
                logger.debug("Hub unavailable; retrying", exc_info=True)
            except Exception as error:  # the daemon outlives any bad answer
                self._listening.failed(error)
                logger.debug("Listening failed", exc_info=True)
            await asyncio.sleep(_POLL_SECONDS)

    async def _watch(self) -> None:
        while True:
            await self._queue.put(self._poll)
            await asyncio.sleep(_POLL_SECONDS)

    def _connected(self) -> None:
        self._listening.worked()
        self._queue.put(self._rejoin)

    def _clicked(self, callback: str) -> None:
        self._queue.put(partial(self._chosen, callback))

    def _published(self, topic: str, payload: object) -> None:
        self._queue.put(partial(self._pressed, Press.published(topic, payload)))

    async def _ended(self, frame_id: str, _generation: FrameGeneration) -> None:
        await self._queue.put(partial(self._closed, frame_id))

    async def _rejoin(self) -> None:
        """Register again: a Hub just joined may hold no entry and no frame."""
        # A confirmed show waiting only for its callback must not be sent again.
        self._entries = {
            sid: entry for sid, entry in self._entries.items() if entry.pending
        }
        self._is_serving = False
        self._discovery.look_again()
        await self._poll()

    async def _poll(self) -> None:
        """Sync, saying once why it cannot; the next round tries again."""
        try:
            await self._sync()
        except ProgrammerError:
            raise
        except Exception as error:
            self._syncing.failed(error)
            logger.debug("Not up to date", exc_info=True)
        else:
            self._syncing.worked()

    async def _sync(self) -> None:
        """Make the Hub's entries and frames match the enabled and opened roots."""
        if not self._is_serving:
            await self._alone(self._offering, self._offer_open)
        await self._discovery.look()
        roots = await asyncio.to_thread(self._roots.read)
        wanted = roots.entries
        # What cannot be read is left exactly as it is until it can be told.
        live = await self._hub.scenes()
        held = self._browsers.keys() | self._entries.keys() | live
        # Until the opened roots are read, one of them may look unwanted.
        for gone in held - set(wanted) if roots.is_complete else ():
            await self._alone(self._trouble(gone), partial(self._drop, gone))
        for scene_id, entry in wanted.items():
            if (error := roots.unreadable.get(scene_id)) is not None:
                self._trouble(scene_id).failed(error)
                continue
            browser = self._browser(scene_id, entry)
            browser.offer_removal(is_removable=scene_id in roots.only_opened)
            job = partial(self._serve, scene_id, entry, is_live=scene_id in live)
            await self._alone(self._trouble(scene_id), job)

    async def _offer_open(self) -> None:
        await self._hub.serve_open()
        self._is_serving = True

    async def _alone(
        self, trouble: TroubleLog, job: Callable[[], Awaitable[None]]
    ) -> None:
        """Run one part of a sync, so its failure stops no other."""
        try:
            await job()
        except ProgrammerError:
            raise
        except Exception as error:
            trouble.failed(error)
            logger.debug("Part of a sync failed", exc_info=True)
        else:
            trouble.worked()

    def _trouble(self, scene_id: str) -> TroubleLog:
        return self._failing.setdefault(
            scene_id, TroubleLog(logger, "A checkout is not up to date")
        )

    async def _drop(self, scene_id: str) -> None:
        await self._hub.forget(scene_id)
        await self._hub.unregister(scene_id)
        self._entries.pop(scene_id, None)
        self._browsers.pop(scene_id, None)

    async def _serve(
        self, scene_id: str, entry: CheckoutEntry, *, is_live: bool
    ) -> None:
        """Keep one checkout's entry and frame right.

        A newly listed or renamed checkout gets its entry. Only a frame the
        Hub still holds can be refreshed without a new click or permit.
        """
        browser = self._browser(scene_id, entry)
        browser.rename(entry.label)
        if is_live:
            await asyncio.to_thread(browser.hold)
        await asyncio.to_thread(browser.flush)
        held = self._entries.get(scene_id)
        if held and held.matches(entry.label, browser):
            await held.register(self._hub, scene_id)
            return
        listed = _MenuEntry(entry.label, browser.is_removable)
        await listed.register(self._hub, scene_id)
        if is_live and not browser.is_closed:
            await self._show(browser)
        self._entries[scene_id] = listed

    def _browser(self, scene_id: str, entry: CheckoutEntry) -> RepositoryBrowser:
        if scene_id not in self._browsers:
            memory = self._roots.view_of(entry.root)
            self._browsers[scene_id] = RepositoryBrowser(entry.root, memory)
        return self._browsers[scene_id]

    async def _show(
        self,
        browser: RepositoryBrowser,
        origin: TerminalOrigin | None = None,
        *,
        landing: Landing | None = None,  # None: the page stays where it is
        is_worth_a_look: bool = False,
    ) -> None:
        request = await asyncio.to_thread(
            browser.request, landing=landing, is_worth_a_look=is_worth_a_look
        )
        await self._hub.show(request, origin)

    async def _open(self, target: OpenTarget, origin: TerminalOrigin) -> Arrival:
        """Show ``target``, leaving a window the person has where it is.

        Raises:
            OpenRefusedError: it was not shown.
        """
        roots = await asyncio.to_thread(self._roots.read, frozenset({target.root}))
        scene_id = RepositoryBrowser.scene_id_for(target.root)
        entry = roots.entries[scene_id]
        is_listed = scene_id in self._entries
        browser = self._browser(scene_id, entry)
        browser.rename(entry.label)
        browser.offer_removal(is_removable=scene_id in roots.only_opened)
        before = await asyncio.to_thread(browser.mark)
        try:
            return await self._present(browser, entry.label, target, origin)
        except OpenRefusedError:
            if not is_listed:
                self._browsers.pop(scene_id, None)
            raise
        except HubRefusedError as error:
            await asyncio.to_thread(browser.return_to, before)
            if not OpenService.permit():
                undo = partial(self._retract, browser, is_listed=is_listed)
                await self._alone(self._trouble(scene_id), undo)
            elif not is_listed:
                self._browsers.pop(scene_id, None)
            elif browser.is_open and scene_id in await self._hub.scenes():
                # A local refusal can still explain itself on the earlier page.
                # Use the original permit; a spent or stale one cannot repaint.
                await self._show_again(browser)
            raise OpenRefusedError.unshown() from error

    async def _present(
        self,
        browser: RepositoryBrowser,
        label: str,
        target: OpenTarget,
        origin: TerminalOrigin,
    ) -> Arrival:
        scene_id = browser.scene_id
        scoped = OpenService.permit() is not None
        live = scene_id in await self._hub.scenes()
        is_on_screen = live and not browser.is_closed
        arrival = await asyncio.to_thread(browser.open_at, target)
        entry = _MenuEntry(label, browser.is_removable)
        if scoped:
            # Spend the permit before any menu mutation. A stale request may
            # neither remove an old window nor repaint it on failure.
            await self._show(
                browser, origin, landing=arrival.landing, is_worth_a_look=is_on_screen
            )
            # The Hub has committed the page. Retain its browser even if the
            # listener drops before the callback registration is acknowledged.
            self._entries[scene_id] = entry
            await self._alone(
                self._trouble(scene_id), partial(entry.register, self._hub, scene_id)
            )
            return arrival
        await entry.register(self._hub, scene_id)
        self._entries[scene_id] = entry
        if not is_on_screen:
            # Never shown, or closed: removing first lets the show open it.
            await self._hub.forget(scene_id)
        # The Display dots a new window itself; one already there needs asking.
        await self._show(
            browser, origin, landing=arrival.landing, is_worth_a_look=is_on_screen
        )
        return arrival

    async def _retract(self, browser: RepositoryBrowser, *, is_listed: bool) -> None:
        """Undo a refused open: take down what is new, or show the old page."""
        if not is_listed:
            await self._drop(browser.scene_id)
        elif browser.scene_id in await self._hub.scenes() and not browser.is_closed:
            await self._show_again(browser)

    async def _chosen(self, callback: str) -> None:
        if (browser := self._browsers.get(callback)) is None:
            return
        await asyncio.to_thread(browser.open)
        await self._show(browser)

    async def _closed(self, frame_id: str) -> None:
        """Remember the close, then take the frame down: the Hub leaves that to us."""
        if frame_id not in self._browsers:
            # A close owed from before a restart can arrive ahead of the first sync.
            roots = await asyncio.to_thread(self._roots.read)
            if (entry := roots.entries.get(frame_id)) is not None:
                self._browser(frame_id, entry)
        if (browser := self._browsers.get(frame_id)) is not None:
            await asyncio.to_thread(browser.close)
        await self._hub.forget(frame_id)

    async def _pressed(self, press: Press) -> None:
        browser = self._browsers.get(press.scene_id)
        if browser is None or browser.is_closed:
            return
        if press.topic is Topic.REMOVE:
            await self._remove(press.scene_id, browser)
            return
        before = await asyncio.to_thread(browser.place)
        landing = await asyncio.to_thread(press.apply, browser)
        await asyncio.to_thread(browser.hold)
        if landing is None:
            return
        try:
            await self._show(browser, landing=landing)
        except HubRefusedError:
            await asyncio.to_thread(browser.return_to, before)
            await self._show_again(browser)

    async def _remove(self, scene_id: str, browser: RepositoryBrowser) -> None:
        """Take an opened root off the menu and its frame down."""
        if not browser.is_removable:
            return
        await asyncio.to_thread(browser.release)
        await self._drop(scene_id)

    async def _show_again(self, browser: RepositoryBrowser) -> None:
        try:
            await self._show(browser)
        except HubRefusedError as error:
            logger.warning("The frame could not show its old page: %s", error)
