"""What Files asks of the Hub, over one declared identity."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Callable
from contextlib import suppress
from typing import Self, final

from punt_lux.client.end_server import EndServer
from punt_lux.client.facade import LuxClient
from punt_lux.client.hub_client import LuxHubClient
from punt_lux.client.request_server import RequestHandler
from punt_lux.wire.model.client_identity import ClientIdentity
from punt_lux.wire.model.terminal_origin import TerminalOrigin
from punt_lux.wire.operations import OpError
from punt_lux.wire.operations.files_requests import OpenFilesRequest
from punt_lux.wire.operations.render import RenderRequest

from .open_service import OpenService
from .topics import Topic

__all__ = ["FilesHub", "HubRefusedError"]

logger = logging.getLogger(__name__)

# Short, so a dead daemon's menu entries leave the menu soon.
_LEASE_SECONDS = 30.0


class HubRefusedError(RuntimeError):
    """The Hub refused what Files asked of it."""


@final
class FilesHub:
    """Menu entries, frames and the listen connection of the Files daemon.

    A client is built for each call, so a Hub that restarted on another port is
    found again.
    """

    _identity: ClientIdentity
    _ends: EndServer
    _listener: LuxHubClient | None
    __slots__ = ("_ends", "_identity", "_listener")

    def __new__(cls, ends: EndServer) -> Self:
        """Declare Files to the Hub, serving its closed frames with ``ends``."""
        self = super().__new__(cls)
        self._identity = ClientIdentity(
            kind="app", name="lux-files", friendly="Files", lease_ttl=_LEASE_SECONDS
        )
        self._ends = ends
        self._listener = None
        return self

    def listener(
        self,
        on_callback: Callable[[str], None],
        on_event: Callable[[str, object], None],
        on_connect: Callable[[], None],
        on_request: RequestHandler,
    ) -> LuxHubClient:
        """Return the listen connection, subscribed to every click in a frame."""
        listener = self._client().listener(
            on_callback=on_callback,
            on_event=on_event,
            on_connect=on_connect,
            on_request=on_request,
            ends=self._ends,
        )
        self._listener = listener
        listener.maintain_files()
        listener.subscribe(*(topic.value for topic in Topic))
        return listener

    async def register(self, scene_id: str, label: str) -> None:
        """Add the menu entry that opens, or raises, the frame ``scene_id``."""
        entry = self._client().callback.register(scene_id, label, frame_id=scene_id)
        self._require(await entry)

    async def serve_open(self) -> None:
        """Register as the one that opens paths on this machine."""
        client = self._client()
        self._require(await client.service.register(OpenFilesRequest.SERVICE))

    async def show(
        self, request: RenderRequest, origin: TerminalOrigin | None = None
    ) -> None:
        """Install the frame; ``origin`` chooses the Room of a new one."""
        if permit := OpenService.permit():
            request = request.model_copy(update={"files_permit": permit})
        self._require(await self._client(origin).scene.show(request))

    async def scenes(self) -> frozenset[str]:
        """Return the ids of the scenes the Hub holds for Files."""
        listed = await self._client().files.scenes()
        if isinstance(listed, OpError):
            raise self._refused(listed)
        return frozenset(listed.scene_ids)

    async def repositories(self) -> frozenset[str]:
        """Return the folders connected clients report; not every client has one."""
        listed = await self._client().files.checkouts()
        if isinstance(listed, OpError):
            raise self._refused(listed)
        return frozenset(listed.roots)

    async def forget(self, scene_id: str) -> None:
        """Remove the frame if the Hub has it, so the next show opens it afresh."""
        result = await self._client().frame.remove(scene_id)
        if isinstance(result, OpError) and not result.frame_gone():
            self._require(result)

    async def unregister(self, scene_id: str) -> None:
        """Withdraw a checkout's menu entry."""
        self._require(await self._client().callback.unregister(scene_id))

    async def withdraw(self, known: set[str]) -> None:
        """Remove every frame and menu entry Files holds, or may hold in ``known``."""
        ready = asyncio.Event()
        listener = self._client().listener(
            on_callback=lambda _: None,
            on_event=lambda _topic, _payload: None,
            on_connect=ready.set,
            ends=self._ends,
        )
        self._listener = listener
        listener.maintain_files()
        task = asyncio.create_task(listener.listen())
        try:
            await asyncio.wait_for(ready.wait(), 5)
            for scene_id in sorted(known | await self.scenes()):
                await self.forget(scene_id)
                await self.unregister(scene_id)
        finally:
            task.cancel()
            with suppress(asyncio.CancelledError):
                await task

    # None: asked from no terminal, so a new frame opens where the person is.
    def _client(self, origin: TerminalOrigin | None = None) -> LuxClient:
        return LuxClient.for_identity(
            self._identity,
            timeout=10.0,
            ends=self._ends,
            origin=origin,
            provider=self._listener,
        )

    @staticmethod
    def _require(result: object) -> None:
        if isinstance(result, OpError):
            raise FilesHub._refused(result)

    @staticmethod
    def _refused(error: OpError) -> HubRefusedError:
        logger.debug("Hub refused: %s", error.reason)
        return HubRefusedError(error.code)
