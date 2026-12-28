"""Serve one menu entry per enabled checkout, and every click in its frame."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable
from functools import partial
from typing import Self, final

from punt_lux.client.end_server import EndServer
from punt_lux.kernel.checkout_roll import CheckoutRoll
from punt_lux.kernel.enabled_checkouts import EnabledCheckouts
from punt_lux.kernel.home_paths import LuxHome
from punt_lux.kernel.programmer_error import ProgrammerError
from punt_lux.wire.model.frame_generation import FrameGeneration

from .browser_state import BrowserState
from .checkout_entry import CheckoutEntry
from .click_queue import ClickQueue
from .files_hub import FilesHub, HubRefusedError
from .press import Press
from .remembered_view import RememberedView
from .repository_browser import RepositoryBrowser
from .repository_discovery import RepositoryDiscovery
from .trouble_log import TroubleLog

__all__ = ["FilesDaemon"]

logger = logging.getLogger(__name__)

_POLL_SECONDS = 2.0


@final
class FilesDaemon:
    """One connection to the Hub, routing each click to its checkout's browser.

    All work runs on one queue: clicks are handled in order, and a slow file
    read never holds up the connection.
    """

    _checkouts: EnabledCheckouts
    _state: BrowserState
    _hub: FilesHub
    _discovery: RepositoryDiscovery
    _queue: ClickQueue
    _browsers: dict[str, RepositoryBrowser]  # by scene id
    _registered: dict[str, str]  # scene id -> the label the Hub was given
    _listening: TroubleLog
    _syncing: TroubleLog
    _failing: dict[str, TroubleLog]  # by scene id
    __slots__ = (
        "_browsers",
        "_checkouts",
        "_discovery",
        "_failing",
        "_hub",
        "_listening",
        "_queue",
        "_registered",
        "_state",
        "_syncing",
    )

    def __new__(cls, home: LuxHome) -> Self:
        """Browse the checkouts listed under ``home``."""
        self = super().__new__(cls)
        self._checkouts = EnabledCheckouts(home)
        self._state = BrowserState(home)
        self._hub = FilesHub(EndServer(self._ended))
        self._discovery = RepositoryDiscovery(self._hub, self._checkouts)
        self._queue = ClickQueue()
        self._browsers, self._registered = {}, {}
        self._listening = TroubleLog(logger, "Listening failed")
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
                    self._clicked, self._published, self._connected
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
        self._registered.clear()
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
        """Make the Hub's entries and frames match the enabled checkouts."""
        await self._discovery.look()
        roll = await asyncio.to_thread(self._checkouts.current)
        wanted = self._entries(roll)
        # What cannot be read is left exactly as it is until it can be told.
        unreadable = {
            RepositoryBrowser.scene_id_for(found.checkout.root): found.error
            for found in roll.unreadable
        }
        live = await self._hub.scenes()
        held = self._browsers.keys() | self._registered.keys() | live
        for gone in held - set(wanted):
            await self._alone(gone, partial(self._drop, gone))
        for scene_id, entry in wanted.items():
            if (error := unreadable.get(scene_id)) is not None:
                self._trouble(scene_id).failed(error)
                continue
            job = partial(self._serve, scene_id, entry, is_live=scene_id in live)
            await self._alone(scene_id, job)

    async def _alone(self, scene_id: str, job: Callable[[], Awaitable[None]]) -> None:
        """Run one checkout's part, so its failure stops no other's."""
        trouble = self._trouble(scene_id)
        try:
            await job()
        except ProgrammerError:
            raise
        except Exception as error:
            trouble.failed(error)
            logger.debug("A checkout is not up to date", exc_info=True)
        else:
            trouble.worked()

    def _trouble(self, scene_id: str) -> TroubleLog:
        return self._failing.setdefault(
            scene_id, TroubleLog(logger, "A checkout is not up to date")
        )

    async def _drop(self, scene_id: str) -> None:
        await self._hub.forget(scene_id)
        await self._hub.unregister(scene_id)
        self._registered.pop(scene_id, None)
        self._browsers.pop(scene_id, None)

    async def _serve(
        self, scene_id: str, entry: CheckoutEntry, *, is_live: bool
    ) -> None:
        """Keep one checkout's entry and frame right.

        A newly listed or renamed checkout gets its entry, and its frame is
        shown if the person left it open or the Hub still holds it.
        """
        browser = self._browser(scene_id, entry)
        browser.rename(entry.label)
        if is_live:
            await asyncio.to_thread(browser.hold)
        await asyncio.to_thread(browser.flush)
        if self._registered.get(scene_id) == entry.label:
            return
        await self._hub.register(scene_id, entry.label)
        if browser.is_open or (is_live and not browser.is_closed):
            if not is_live:
                await self._hub.forget(scene_id)
            await self._show(browser)
        self._registered[scene_id] = entry.label

    @staticmethod
    def _entries(roll: CheckoutRoll) -> dict[str, CheckoutEntry]:
        """Name each checkout that is, or may be, enabled, by its scene id."""
        return {
            RepositoryBrowser.scene_id_for(entry.root): entry
            for entry in CheckoutEntry.naming(roll.known)
        }

    def _browser(self, scene_id: str, entry: CheckoutEntry) -> RepositoryBrowser:
        if scene_id not in self._browsers:
            memory = RememberedView(self._state, entry.root)
            self._browsers[scene_id] = RepositoryBrowser(entry.root, memory)
        return self._browsers[scene_id]

    async def _show(self, browser: RepositoryBrowser) -> None:
        await self._hub.show(await asyncio.to_thread(browser.request))

    async def _chosen(self, callback: str) -> None:
        if (browser := self._browsers.get(callback)) is None:
            return
        await asyncio.to_thread(browser.open)
        await self._show(browser)

    async def _closed(self, frame_id: str) -> None:
        """Remember the close, then take the frame down: the Hub leaves that to us."""
        if frame_id not in self._browsers:
            # A close owed from before a restart can arrive ahead of the first sync.
            roll = await asyncio.to_thread(self._checkouts.current)
            if (entry := self._entries(roll).get(frame_id)) is not None:
                self._browser(frame_id, entry)
        if (browser := self._browsers.get(frame_id)) is not None:
            await asyncio.to_thread(browser.close)
        await self._hub.forget(frame_id)

    async def _pressed(self, press: Press) -> None:
        browser = self._browsers.get(press.scene_id)
        if browser is None or browser.is_closed:
            return
        before = await asyncio.to_thread(browser.place)
        is_changed = await asyncio.to_thread(press.apply, browser)
        await asyncio.to_thread(browser.hold)
        if not is_changed:
            return
        try:
            await self._show(browser)
        except HubRefusedError:
            await asyncio.to_thread(browser.return_to, before)
            await self._show_again(browser)

    async def _show_again(self, browser: RepositoryBrowser) -> None:
        try:
            await self._show(browser)
        except HubRefusedError as error:
            logger.warning("The frame could not show its old page: %s", error)
