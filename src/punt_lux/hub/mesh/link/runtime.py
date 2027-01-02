"""Attach one live Room mesh to the Hub's consent and introduction owner."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from contextlib import suppress
from dataclasses import dataclass, field
from functools import partial
from typing import Literal, Protocol, Self, final, runtime_checkable

from punt_lux.hub.mesh.link import MeshCredentials, Peer, RoomMesh, RoomSession
from punt_lux.hub.mesh.link.identity import Introduction

_log = logging.getLogger(__name__)


@runtime_checkable
class SavedRoster(Protocol):
    """Find persisted expectations without relying on live consent."""

    def expected_layouts(self) -> tuple[str, ...]: ...


def saved_layouts(handler: object) -> tuple[str, ...]:
    """Only persistent consumers can retain expectations across restarts."""
    return handler.expected_layouts() if isinstance(handler, SavedRoster) else ()


@runtime_checkable
class RosterSink(Protocol):
    """Track expected stores independently of successful connections."""

    def expect(self, layout: str, peers: tuple[str, ...]) -> None: ...


def notify_roster(handler: object, layout: str, peers: tuple[str, ...]) -> None:
    """Notify handlers with a roster consumer, including offline stores."""
    if isinstance(handler, RosterSink):
        handler.expect(layout, peers)


class Choice(Protocol):
    """The effective local declaration, including unsaved withdrawals."""

    @property
    def action(self) -> Literal["join", "withdraw"]: ...

    @property
    def layout_id(self) -> str: ...

    @property
    def generation(self) -> int: ...

    @property
    def peer(self) -> Introduction: ...


class Roster(Protocol):
    """The trusted snapshot returned by the Display handoff."""

    @property
    def layout_id(self) -> str: ...

    @property
    def revision(self) -> int: ...

    @property
    def peers(self) -> Sequence[Introduction]: ...


@runtime_checkable
class RosterNotifications(Protocol):
    """Interrupt the periodic cache check on receipt of a new introduction."""

    def listen(self, notify: Callable[[], None] | None) -> None: ...


class Handoff(Protocol):
    """The same RosterHandoff used by MeshControl, including live overrides."""

    @property
    def choice(self) -> Choice | None: ...

    def current(self, layout_id: str) -> Roster | None: ...


@final
@dataclass(frozen=True, slots=True)
class PendingRoster:
    """Report missing peers without supplying endpoints for admission."""

    remote_ids: tuple[str, ...]


@runtime_checkable
class _StoredHandoff(Protocol):
    """Propagate storage errors to the runtime's retry loop."""

    def read_roster(self, layout_id: str) -> Roster | PendingRoster | None: ...


@runtime_checkable
class _OfflineReads(Protocol):
    """Recover only the reader's missing-peer indicators."""

    def restore_reads(self, layout: str) -> None: ...


@final
@dataclass(slots=True)
class _ExpectedPeers:
    """Keep the last notified layout even when an outage closes the mesh."""

    handler: object
    _reported: dict[str, tuple[str, ...] | None] = field(
        default_factory=dict[str, tuple[str, ...] | None]
    )
    _startup: bool = True
    _reporting: asyncio.Lock = field(default_factory=asyncio.Lock)

    async def replace(
        self,
        choice: Choice | None,
        peers: tuple[str, ...] | None,
        stale: Callable[[], bool] = lambda: False,
    ) -> None:
        """Serialize replacements, including clears, with earlier worker writes."""
        async with self._reporting:
            if stale():
                return
            # Dispatch updates frame readers before writing the board. A failure
            # enumerating old layouts must not conceal known missing peers.
            if choice is not None and peers is not None:
                await self._write(choice.layout_id, peers)
            await self._clear_previous(choice, stale)
            if choice is not None and peers is None and not stale():
                await self._restore_reads(choice.layout_id)

    async def _restore_reads(self, layout: str) -> None:
        """Restore missing-peer indicators only while the roster is unavailable."""
        if self._reported.get(layout) is None and isinstance(
            self.handler, _OfflineReads
        ):
            await self._finish(partial(self.handler.restore_reads, layout))

    async def _clear_previous(
        self, choice: Choice | None, stale: Callable[[], bool]
    ) -> None:
        if self._startup:
            layouts = await asyncio.to_thread(saved_layouts, self.handler)
            for layout in layouts:
                self._reported.setdefault(layout, None)
            self._startup = False
        for old in tuple(self._reported):
            if stale():
                return
            if choice is None or old != choice.layout_id:
                await self._write(old, ())
                del self._reported[old]

    async def _write(self, layout: str, peers: tuple[str, ...]) -> None:
        if self._reported.get(layout) != peers:
            # A failed board write may already have changed frame reads.
            self._reported[layout] = None
            await self._finish(partial(notify_roster, self.handler, layout, peers))
            self._reported[layout] = peers

    @staticmethod
    async def _finish(write: Callable[[], None]) -> None:
        # A cancelled waiter cannot stop the thread. Hold the reporting lock
        # through repeated cancellation until the write has actually finished.
        worker = asyncio.get_running_loop().run_in_executor(None, write)
        try:
            await asyncio.wait({worker})
        except asyncio.CancelledError:
            # Keep the original cancellation and its reason. Further cancellation
            # requests must not let a later withdrawal overtake this write.
            while not worker.done():
                with suppress(asyncio.CancelledError):
                    await asyncio.wait({worker})
            if error := worker.exception():
                _log.warning(
                    "Room coverage write failed during cancellation", exc_info=error
                )
            raise
        worker.result()


@final
class RoomRuntime:
    """Follow one Display authority from startup until the Hub cancels run."""

    _handoff: Handoff
    _credentials: MeshCredentials
    _handler: Callable[[RoomSession], Awaitable[None]]
    _mesh: RoomMesh | None
    _choice: Choice | None
    _wake: asyncio.Event
    _suspended: bool
    _expected: _ExpectedPeers

    def __new__(
        cls,
        handoff: Handoff,
        credentials: MeshCredentials,
        handler: Callable[[RoomSession], Awaitable[None]],
    ) -> Self:
        self = super().__new__(cls)
        self._handoff = handoff
        self._credentials = credentials
        self._handler = handler
        self._mesh = None
        self._choice = None
        self._wake = asyncio.Event()
        self._suspended = False
        self._expected = _ExpectedPeers(handler)
        return self

    def stop_traffic(self) -> None:
        """Revoke links now so consent storage need not wait for SQLite."""
        self._suspended = True
        self._wake.set()
        self._choice = None
        if self._mesh is not None:
            self._mesh.revoke()

    async def suspend(self) -> None:
        """Stop traffic and wait for outstanding work to finish."""
        self.stop_traffic()
        await self._retire()

    async def changed(self) -> None:
        """Retire superseded consent, preserving an identical repeated join."""
        try:
            choice = await asyncio.to_thread(lambda: self._handoff.choice)
            if self._choice is not None and self._choice == choice:
                return
            self._suspended = True
            self._wake.set()
            await self._retire()
            if choice is None or choice.action == "withdraw":
                await self._expected.replace(choice, ())
        finally:
            self._suspended = False
            self._wake.set()

    async def _retire(self) -> None:
        old, self._mesh = self._mesh, None
        self._choice = None
        if old is not None:
            await old.close()

    async def run(self) -> None:
        """Observe new cached introductions even without a CLI change."""
        loop = asyncio.get_running_loop()

        def wake() -> None:
            loop.call_soon_threadsafe(self._wake.set)

        if isinstance(self._handoff, RosterNotifications):
            self._handoff.listen(wake)
        try:
            while True:
                self._wake.clear()
                if self._suspended:
                    await self._wake.wait()
                    continue
                try:
                    await self._refresh()
                except (OSError, ValueError):
                    await self._retire()
                    _log.warning(
                        "Check Room sharing consent and introductions; retrying"
                    )
                try:
                    await asyncio.wait_for(self._wake.wait(), 0.5)
                except TimeoutError:
                    continue
        finally:
            if isinstance(self._handoff, RosterNotifications):
                self._handoff.listen(None)
            await self._retire()

    def _stale(self) -> bool:
        return self._wake.is_set() or self._suspended

    async def _refresh(self) -> None:
        choice = await asyncio.to_thread(lambda: self._handoff.choice)
        if self._stale():
            return
        if self._choice != choice:
            await self._retire()
        if self._stale():
            return
        if choice is None or choice.action == "withdraw":
            await self._expected.replace(choice, (), self._stale)
            return
        await self._refresh_roster(choice)

    async def _refresh_roster(self, choice: Choice) -> None:
        read = (
            self._handoff.read_roster
            if isinstance(self._handoff, _StoredHandoff)
            else self._handoff.current
        )
        try:
            roster = await asyncio.to_thread(read, choice.layout_id)
        except (OSError, ValueError):
            await self._retire()
            await self._expected.replace(choice, None, self._stale)
            raise
        if self._stale():
            return
        if isinstance(roster, PendingRoster):
            await self._retire()
            await self._expected.replace(choice, roster.remote_ids, self._stale)
            return
        if roster is None or roster.layout_id != choice.layout_id:
            await self._retire()
            await self._expected.replace(choice, (), self._stale)
            return
        if self._mesh is None:
            self._choice = choice
            self._mesh = RoomMesh(
                Peer.pin(choice.peer), self._credentials, self._handler
            )
        self._mesh.update(roster.layout_id, roster.revision, roster.peers)
        await self._expected.replace(choice, self._mesh.remote_ids(), self._stale)
