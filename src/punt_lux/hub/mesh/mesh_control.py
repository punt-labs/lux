"""Run Room sharing choices in the Hub process that owns the active links."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

from punt_lux.hub.hub_instance import HubInstance
from punt_lux.hub.mesh.roster_handoff import RosterHandoff, RosterSession
from punt_lux.hub.mesh.roster_intent import RosterIntent
from punt_lux.wire.mesh.roster import MeshPeer
from punt_lux.wire.model.hub_id import HubId
from punt_lux.wire.model.messages.connect_message import MeshDeclaration

if TYPE_CHECKING:
    from collections.abc import Callable
    from pathlib import Path

__all__ = ["MeshControl"]


@final
class MeshControl:
    """Derive the authenticated local store at the Hub, never from CLI inputs."""

    __slots__ = ("_handoff", "_instance", "_intent")
    _intent: RosterIntent
    _instance: HubInstance
    _handoff: RosterHandoff

    def __new__(cls, directory: Path, authority: str) -> Self:
        self = super().__new__(cls)
        self._instance = HubInstance(directory)
        self._intent = RosterIntent(directory, authority)
        self._handoff = RosterHandoff(directory, authority)
        return self

    def execute(self, request: object) -> str:
        """Apply one command, leaving policy unchanged for invalid requests."""
        match request:
            case {
                "action": "on",
                "layout": str(layout),
                "host": str(host),
                "port": int(port),
            }:
                self._enable(layout, host, port)
            case {"action": "off"}:
                self._intent.disable(self._instance)
            case {"action": "status"}:
                return self.status()
            case _:
                raise ValueError("unknown Room control request")
        return self.status()

    @property
    def handoff(self) -> RosterHandoff:
        """Share the exact live consent owner with the Room transport."""
        return self._handoff

    def _enable(self, layout: str, host: str, port: int) -> None:
        if not self._intent.recover(self._instance):
            raise ValueError(self._intent.warning)
        ident = self._instance.instance_id()
        if not ident:
            raise ValueError("Cannot share Rooms without a valid Hub instance ID.")
        node = MeshPeer(ident, HubId.current().hostname, host, port)
        prior = self._handoff.choice
        if prior and self._unchanged(prior, layout, node):
            return
        generation = prior.generation + 1 if prior else 1
        self._handoff.configure(MeshDeclaration("join", node, layout, generation))

    @staticmethod
    def _unchanged(prior: MeshDeclaration, layout: str, node: MeshPeer) -> bool:
        if prior.peer.instance_id != node.instance_id:
            raise ValueError("The saved choice belongs to another Hub store.")
        if prior.action == "withdraw":
            return False
        if prior.layout_id != layout:
            raise ValueError("Turn off Room sharing before switching layouts.")
        return prior.peer == node

    def announce(self, send: Callable[[RosterSession], None]) -> None:
        """Publish the newest local choice on the existing verified Display dial."""
        if not self._intent.recover(self._instance):
            raise OSError(self._intent.warning)
        choice = self._handoff.declaration(
            self._instance.existing_id(), HubId.current().hostname
        )
        if choice is not None:
            send(RosterSession(self._handoff, choice))

    def status(self) -> str:
        """Report intent independently of whether the Display is reachable."""
        if warning := self._handoff.warning:
            return f"Warning: Room sharing off. {warning}"
        choice = self._handoff.choice
        if choice is None or choice.action == "withdraw":
            return "Room sharing off."
        roster = self._handoff.current(choice.layout_id)
        progress = (
            "awaiting introductions"
            if roster is None
            else (
                f"roster revision {roster.revision}, "
                f"{len(roster.peers)} Hubs including this one"
            )
        )
        return (
            f"Room sharing on for {choice.layout_id}; "
            f"host {choice.peer.host}, port {choice.peer.port}; {progress}."
        )
