"""Owner-only Room controls, available while the local Hub runs."""

from __future__ import annotations

import asyncio
import json
import logging
import os
from contextlib import asynccontextmanager, suppress
from dataclasses import dataclass
from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.display_busy import DisplayBusyError
from punt_lux.hub.mesh.introduction_feedback import IntroductionFeedback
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

_COVERAGE_WARNING = "Board coverage may be stale. Retrying automatically."


@final
@dataclass(slots=True)
class _WithdrawalCleanup:
    """Bound the CLI wait while the Hub owns any unfinished coverage write."""

    _tasks: asyncio.TaskGroup
    _pending: asyncio.Task[bool] | None = None

    def cancel(self) -> None:
        """Drop queued clears. The runtime drains writes already in SQLite."""
        if self._pending is not None:
            self._pending.cancel()
            self._pending = None

    async def report(self, runtime: RoomRuntime, response: str) -> str:
        """Leave most of the CLI's five seconds available for consent storage."""
        task = self._start(runtime)
        done, _ = await asyncio.wait({task}, timeout=0.25)
        if done and not task.cancelled() and task.result():
            return response
        return f"Warning: {response.removeprefix('Warning: ')} {_COVERAGE_WARNING}"

    def _start(self, runtime: RoomRuntime) -> asyncio.Task[bool]:
        if self._pending is None or self._pending.done():
            self._pending = self._tasks.create_task(self._clear(runtime))
        return self._pending

    @staticmethod
    async def _clear(runtime: RoomRuntime) -> bool:
        try:
            await runtime.changed()
        except (OSError, ValueError):
            # changed() wakes the runtime to retry using the latest choice.
            logger.warning(_COVERAGE_WARNING)
            return False
        return True


@final
class MeshAdmin:
    """Keep membership administration outside all network client APIs."""

    _control: MeshControl
    _socket: Path
    _announce: Callable[[RosterSession], None]
    _feedback: IntroductionFeedback
    _serial: asyncio.Lock
    _runtime: RoomRuntime | None
    _dispatch: MeshDispatch
    _cleanup: _WithdrawalCleanup | None
    __slots__ = (
        "_announce",
        "_cleanup",
        "_control",
        "_dispatch",
        "_feedback",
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
        *,
        feedback: IntroductionFeedback | None = None,
    ) -> Self:
        self = super().__new__(cls)
        paths = HubPaths()
        paths.prepare()
        self._socket = paths.dir / f"mesh-{os.getpid()}.sock"
        self._control = MeshControl(paths.dir, authority)
        self._dispatch = dispatch
        self._cleanup = None
        self._runtime = (
            RoomRuntime(self._control.handoff, credentials, dispatch)
            if credentials is not None
            else None
        )
        self._announce = announce
        self._feedback = feedback or IntroductionFeedback()
        self._serial = asyncio.Lock()
        return self

    @asynccontextmanager
    async def running(self) -> AsyncGenerator[None]:
        """Restore consent from disk independently of the Display and CLI sockets."""
        with self._feedback.listening():
            async with asyncio.TaskGroup() as tasks:
                cleanup = self._cleanup = _WithdrawalCleanup(tasks)
                worker = (
                    tasks.create_task(self._runtime.run()) if self._runtime else None
                )
                publisher = tasks.create_task(self._publish())
                try:
                    async with self._listen():
                        yield
                finally:
                    self._cleanup = None
                    cleanup.cancel()
                    publisher.cancel()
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
            yield

    async def _publish(self) -> None:
        while True:
            await self._feedback.wake.wait()
            self._feedback.wake.clear()
            await self._announce_latest()

    async def _announce_latest(self) -> None:
        delay = 1
        while not self._feedback.wake.is_set():
            try:
                await asyncio.to_thread(self._control.announce, self._send)
                return
            except (OSError, RuntimeError, ValueError, DisplayBusyError):
                if delay == 1:
                    logger.warning("Room choice pending; retrying Display introduction")
            with suppress(TimeoutError):
                await asyncio.wait_for(self._feedback.wake.wait(), delay)
            delay = min(delay * 2, 30)

    def _send(self, session: RosterSession) -> None:
        if self._feedback.admit(session.declaration):
            self._announce(session)
        else:
            session.close()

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
                return f"{status} {self._dispatch.status()}{self._feedback.status()}"
            case {"action": "off"}:
                return await self._withdraw(request)
            case {"action": "on"}:
                response = await asyncio.to_thread(self._control.execute, request)
                if self._cleanup is not None:
                    self._cleanup.cancel()
            case _:
                raise ValueError("unknown Room control request")
        self._feedback.changed()
        if self._runtime is not None:
            await self._runtime.changed()
        return response

    async def _withdraw(self, request: object) -> str:
        self._feedback.pause()
        if self._runtime is not None:
            await self._runtime.suspend()
        response = await asyncio.to_thread(self._control.execute, request)
        self._feedback.changed()
        if self._runtime is not None and self._cleanup is not None:
            return await self._cleanup.report(self._runtime, response)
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
