"""Ports the callback router depends on — the live-session read and a leg's wake.

The router decides where a click goes, and it needs two things it does not own to
decide: which sessions are still in lease, and how to nudge a session that is
holding a live connection. Both arrive as structural ports so the routing is
tested against fakes rather than a client registry and a socket:

- ``LiveSessions`` — the sessions whose lease has not lapsed (the Hub's client
  registry), read before the router's lock so the two never nest.
- ``CallbackListener`` — a persistent leg's payload-less wake, registered for as
  long as its connection lives.
- ``CompanionLeg`` — a leg that may only accompany a session's inbox.
- ``CallProvider`` — a leg that also serves typed requests, and so must resolve the
  calls pending on it when its session ends.
"""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, runtime_checkable

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.hub.client_session import ClientSession
    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["CallProvider", "CallbackListener", "CompanionLeg", "LiveSessions"]


@runtime_checkable
class LiveSessions(Protocol):
    """The live-session read the router routes against — the sessions still in lease."""

    def live_sessions(self) -> Mapping[ConnectionId, ClientSession]:
        """Return the sessions whose lease has not lapsed, sweeping the expired."""
        ...


@runtime_checkable
class CallbackListener(Protocol):
    """Wake a persistent leg when a routed invocation reaches its inbox.

    Payload-less by design, like the replicator's menu flag: the leg reads the hold
    itself on waking, so the wake carries no state the hold does not already own.
    """

    def wake(self) -> None:
        """Signal that a routed invocation is waiting for this connection."""
        ...


@runtime_checkable
class CompanionLeg(Protocol):
    """A leg that says whether it only accompanies its session's inbox."""

    @property
    def accompanies_inbox(self) -> bool:
        """Whether the session hears through its inbox, so the leg is not asked."""
        ...


@runtime_checkable
class CallProvider(Protocol):
    """A leg that serves typed requests (DES-107).

    The lifecycle step that takes a leg away calls ``end_calls`` so every call
    pending on it resolves as lost in that same step, not at its deadline.
    """

    def end_calls(self) -> None:
        """Resolve every call pending on this leg's session as lost."""
        ...
