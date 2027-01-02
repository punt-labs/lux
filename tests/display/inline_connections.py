"""The connection thread's decisions, run inline for a render loop that has no thread.

A test that builds a windowless ``RenderLoop`` feeds it what a client would have
sent. ``feed`` runs the real ``PeerHandler`` on the message -- the identity gates,
the manifest's live-Hub set, the three queries the connection thread answers -- and
applies the arrivals it produces to the loop, in order. Nothing here is a second
implementation of those rules.
"""

from __future__ import annotations

import socket
import weakref
from typing import TYPE_CHECKING, Literal

from punt_lux.display.connection.client_generation import ClientGeneration
from punt_lux.display.connection.outbound import Reply
from punt_lux.display.connection.peer_handler import PeerHandler
from punt_lux.wire.model import ConnectMessage, QueryRequest, QueryResponse
from punt_lux.wire.model.identity import HubId

if TYPE_CHECKING:
    from punt_lux.display.connection.frame_handler import FrameDecision
    from punt_lux.display.render_loop import RenderLoop
    from punt_lux.wire.model import Message

__all__ = [
    "admit",
    "clients_of",
    "depart",
    "drain_replies",
    "feed",
    "identify",
    "is_listening",
    "name_of",
    "replies_sent",
    "shutdown",
]

_RIGS: weakref.WeakKeyDictionary[RenderLoop, _Rig] = weakref.WeakKeyDictionary()


class _Descriptor:
    """A socket stand-in that is only a descriptor number, with no peer to ask."""

    family = socket.AF_UNSPEC

    def __init__(self, fd: int) -> None:
        self._fd = fd

    def fileno(self) -> int:
        return self._fd

    def getsockopt(self, *_args: object) -> bytes:
        raise OSError("no peer")


class _Rig:
    """One loop's inline peer handler, and what the connection thread would send."""

    def __init__(self, loop: RenderLoop) -> None:
        self.loop = loop
        self.handler = PeerHandler.standard(loop._intake.handoff.log)
        self.admitted: set[int] = set()
        self.sent: list[Message] = []
        self.is_listening = False

    def generation(self, client: object) -> ClientGeneration:
        peer = _Descriptor(client) if isinstance(client, int) else client
        fd = peer.fileno()  # type: ignore[attr-defined]
        generation = ClientGeneration(fd)
        if fd not in self.admitted:
            self.admitted.add(fd)
            self.handler.admitted(generation, peer)  # type: ignore[arg-type]
        return generation

    def run(self, generation: ClientGeneration, message: Message) -> FrameDecision:
        decision = self.handler.handle(generation, message)
        for stale in decision.ends:
            self.depart(stale)
        for arrival in decision.arrivals:
            self.loop._intake.apply(arrival)
        self.sent.extend(decision.replies)
        if not decision.keep_open:
            self.depart(generation)
        return decision

    def depart(self, generation: ClientGeneration) -> None:
        if generation.value not in self.admitted:
            return
        self.admitted.discard(generation.value)
        for arrival in self.handler.departed(generation):
            self.loop._intake.apply(arrival)


def _rig(loop: RenderLoop) -> _Rig:
    rig = _RIGS.get(loop)
    if rig is None:
        rig = _RIGS[loop] = _Rig(loop)
    return rig


def identify(
    loop: RenderLoop,
    client: object,
    *,
    kind: Literal["hub", "test"] = "hub",
    name: str = "test-hub",
    connect_time: float = 0.0,
    hub_id: HubId | None = None,
) -> ClientGeneration:
    """Have ``client`` (a socket or a descriptor number) identify, as a Connect does."""
    rig = _rig(loop)
    generation = rig.generation(client)
    hub = HubId.stub() if hub_id is None else hub_id
    rig.run(generation, ConnectMessage(name=name, kind=kind, hub_id=hub.wire_token))
    return generation


def feed(loop: RenderLoop, client: object, message: Message) -> FrameDecision:
    """Deliver ``message`` from ``client`` as the connection thread would decide it."""
    rig = _rig(loop)
    return rig.run(rig.generation(client), message)


def depart(loop: RenderLoop, client: object) -> None:
    """End ``client``'s connection: the render loop learns who left."""
    rig = _rig(loop)
    rig.depart(rig.generation(client))


def replies_sent(loop: RenderLoop) -> list[Message]:
    """Return what the connection thread itself answered: pongs, queries, refusals."""
    return list(_rig(loop).sent)


def drain_replies(loop: RenderLoop) -> list[Reply]:
    """Return the replies the render loop posted to its outbox, oldest first."""
    return [r for r in loop._intake.handoff.outbox.drain() if isinstance(r, Reply)]


def clients_of(loop: RenderLoop) -> frozenset[int]:
    """Return the descriptor numbers of the clients connected to ``loop``."""
    return frozenset(_rig(loop).admitted)


def is_listening(loop: RenderLoop) -> bool:
    """Return whether the inline connections still listen (until ``shutdown``)."""
    return _rig(loop).is_listening


def shutdown(loop: RenderLoop) -> None:
    """End every client and stop listening, as the connection thread does on Stop."""
    rig = _rig(loop)
    for fd in sorted(rig.admitted):
        rig.depart(ClientGeneration(fd))
    rig.is_listening = False


def admit(loop: RenderLoop, client: object) -> ClientGeneration:
    """Admit ``client`` as the listener would on accept: connected, not identified."""
    return _rig(loop).generation(client)


def name_of(loop: RenderLoop, client: object) -> str | None:
    """Return the display name ``client`` declared, as ``list_clients`` reports it."""
    rig = _rig(loop)
    generation = rig.generation(client)
    decision = rig.handler.handle(generation, QueryRequest(id=1, method="list_clients"))
    (reply,) = decision.replies
    assert isinstance(reply, QueryResponse)
    rows = reply.result["clients"]
    return next(
        (row["name"] for row in rows if row["connection_id"] == generation.value),
        None,
    )
