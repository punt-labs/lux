"""Owner-only Room controls, available while the local Hub runs."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager, suppress
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.display_busy import DisplayBusyError
from punt_lux.hub.mesh.link.runtime import RoomRuntime
from punt_lux.hub.mesh.mesh_control import MeshControl
from punt_lux.hub.mesh.roster_handoff import RosterSession
from punt_lux.kernel.hub_paths import HubPaths

if TYPE_CHECKING:
    from collections.abc import AsyncGenerator, Callable
    from pathlib import Path

    from punt_lux.hub.mesh.dispatch import MeshDispatch
    from punt_lux.hub.mesh.link import MeshCredentials

logger = logging.getLogger(__name__)
__all__ = ["MeshAdmin"]


@final
class MeshAdmin:
    """Keep membership administration outside all network client APIs."""

    _control: MeshControl
    _socket: Path
    _announce: Callable[[RosterSession], None]
    _changed: asyncio.Event
    _serial: asyncio.Lock
    _runtime: RoomRuntime | None
    _dispatch: MeshDispatch
    __slots__ = (
        "_announce",
        "_changed",
        "_control",
        "_dispatch",
        "_runtime",
        "_serial",
        "_socket",
    )

    def __new__(
        cls,
        authority: str,
        announce: Callable[[RosterSession], None],
        credentials: MeshCredentials | None,
        dispatch: MeshDispatch,
    ) -> Self:
        self = super().__new__(cls)
        paths = HubPaths()
        paths.prepare()
        self._socket = paths.dir / f"mesh-{os.getpid()}.sock"
        self._control = MeshControl(paths.dir, authority)
        self._dispatch = dispatch
        self._runtime = (
            RoomRuntime(self._control.handoff, credentials, dispatch)
            if credentials is not None
            else None
        )
        self._announce = announce
        self._changed = asyncio.Event()
        self._serial = asyncio.Lock()
        return self

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        """Restore consent from disk independently of the Display and CLI sockets."""
        async with asyncio.TaskGroup() as tasks:
            worker = tasks.create_task(self._runtime.run()) if self._runtime else None
            try:
                async with self._listen():
                    yield
            finally:
                if worker is not None:
                    worker.cancel()

    @asynccontextmanager
    async def _listen(self) -> AsyncGenerator[None]:
        """Bind in the private Hub directory only for this process lifetime."""
        try:
            server = await asyncio.start_unix_server(
                self._serve, path=self._socket, limit=1024
            )
        except OSError:
            logger.exception("Room CLI unavailable; check the Hub state directory")
            yield
            return
        async with server:
            publisher = asyncio.create_task(self._publish())
            try:
                yield
            finally:
                publisher.cancel()
                with suppress(asyncio.CancelledError):
                    await publisher

    async def _publish(self) -> None:
        while True:
            await self._changed.wait()
            self._changed.clear()
            await self._announce_latest()

    async def _announce_latest(self) -> None:
        delay = 1
        while not self._changed.is_set():
            try:
                await asyncio.to_thread(self._control.announce, self._announce)
                return
            except (OSError, RuntimeError, ValueError, DisplayBusyError):
                if delay == 1:
                    logger.warning("Room choice pending; retrying Display introduction")
            with suppress(TimeoutError):
                await asyncio.wait_for(self._changed.wait(), delay)
            delay = min(delay * 2, 30)

    async def _answer(self, reader: asyncio.StreamReader) -> str:
        try:
            line = await asyncio.wait_for(reader.readuntil(b"\n"), timeout=3)
            request: object = json.loads(line)
            async with self._serial:
                return await self._execute(request)
        except (
            asyncio.IncompleteReadError,
            asyncio.LimitOverrunError,
            TimeoutError,
            RecursionError,
        ):
            return "Error: invalid Room control request."
        except ValueError as error:
            return f"Error: {error}"
        except OSError:
            return "Error: check write access to the private Hub directory."

    async def _execute(self, request: object) -> str:
        match request:
            case {"action": "status"}:
                status = await asyncio.to_thread(self._control.status)
                return f"{status} {self._dispatch.status()}"
            case {"action": "off"}:
                if self._runtime is not None:
                    await self._runtime.suspend()
                response = await asyncio.to_thread(self._control.execute, request)
            case {"action": "on"}:
                response = await asyncio.to_thread(self._control.execute, request)
            case _:
                raise ValueError("unknown Room control request")
        self._changed.set()
        if self._runtime is not None:
            await self._runtime.changed()
        return response

    async def _serve(
        self, reader: asyncio.StreamReader, writer: asyncio.StreamWriter
    ) -> None:
        try:
            response = await self._answer(reader)
            writer.write(response.encode() + b"\n")
            await writer.drain()
        except ConnectionError:
            logger.debug("Room CLI disconnected")
        finally:
            writer.close()
