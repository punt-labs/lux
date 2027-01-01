"""Attach one live Room mesh to the Hub's consent and introduction owner."""

from __future__ import annotations

import asyncio
import logging
from collections.abc import Awaitable, Callable, Sequence
from typing import Literal, Protocol, Self, final

from punt_lux.hub.mesh.link import MeshCredentials, Peer, RoomMesh, RoomSession
from punt_lux.hub.mesh.link.identity import Introduction

_log = logging.getLogger(__name__)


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
        return self

    async def changed(self) -> None:
        """Invalidate all old work before acknowledging an on or off command."""
        self._wake.set()
        await self._retire()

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
        if choice is None or choice.action != "join" or self._wake.is_set():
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
