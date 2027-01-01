"""Attach one live Room mesh to the Hub's consent and introduction owner."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Literal, Protocol, Self, final, runtime_checkable

from punt_lux.hub.mesh.link import MeshCredentials, Peer, RoomMesh, RoomSession
from punt_lux.hub.mesh.link.identity import Introduction

_log = logging.getLogger(__name__)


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


class Handoff(Protocol):
    """The same RosterHandoff used by MeshControl, including live overrides."""

    @property
    def choice(self) -> Choice | None: ...

    def current(self, layout_id: str) -> Roster | None: ...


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
    _reported: tuple[str, tuple[str, ...]] | None
    _reporting: asyncio.Lock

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
        self._reported = None
        self._reporting = asyncio.Lock()
        return self

    async def suspend(self) -> None:
        """Stop traffic before the first attempt to persist a withdrawal."""
        self._suspended = True
        self._wake.set()
        await self._retire()

    async def changed(self) -> None:
        """Retire superseded consent, preserving an identical repeated join."""
        choice = await asyncio.to_thread(lambda: self._handoff.choice)
        if self._choice is not None and self._choice == choice:
            return
        self._suspended = False
        self._wake.set()
        await self._retire()
        if choice and choice.action == "withdraw":
            await self._report(choice.layout_id, ())

    async def _retire(self) -> None:
        old, self._mesh = self._mesh, None
        self._choice = None
        if old is not None:
            await old.close()

    async def run(self) -> None:
        """Observe new cached introductions even without a CLI change."""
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
            await self._retire()

    async def _refresh(self) -> None:
        choice = await asyncio.to_thread(lambda: self._handoff.choice)
        if self._choice != choice:
            await self._retire()
        if choice is None or self._wake.is_set():
            return
        if choice.action == "withdraw":
            await self._report(choice.layout_id, ())
            return
        roster = await asyncio.to_thread(self._handoff.current, choice.layout_id)
        if (
            roster is None
            or roster.layout_id != choice.layout_id
            or self._wake.is_set()
        ):
            await self._retire()
            return
        if self._mesh is None:
            self._choice = choice
            self._mesh = RoomMesh(
                Peer.pin(choice.peer), self._credentials, self._handler
            )
        self._mesh.update(roster.layout_id, roster.revision, roster.peers)
        await self._report(roster.layout_id, self._mesh.remote_ids())

    async def _report(self, layout: str, peers: tuple[str, ...]) -> None:
        """Serialize roster writes so a slow update cannot undo a withdrawal."""
        async with self._reporting:
            if peers and (self._suspended or self._wake.is_set()):
                return
            if (layout, peers) != self._reported:
                await asyncio.to_thread(notify_roster, self._handler, layout, peers)
                self._reported = layout, peers
