"""Authenticate a pair against one Display introduction."""

from __future__ import annotations

import json
import re
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Self, final

from punt_lux.hub.mesh.link.channel import Channel
from punt_lux.hub.mesh.link.identity import Introduction, Peer
from punt_lux.hub.mesh.link.session import RoomSession
from punt_lux.wire.mesh.hello import RoomHello


@final
@dataclass(frozen=True, slots=True)
class Admission:
    """An immutable roster snapshot for the lifetime of a handshake."""

    local: Peer
    layout_id: str
    revision: int
    peers: tuple[Peer, ...]

    def snapshot(
        self, layout_id: str, revision: int, peers: Sequence[Introduction]
    ) -> Self:
        """Validate an entire introduction before changing any live pair."""
        if (
            not re.fullmatch("[A-Za-z0-9_-]{1,128}", layout_id)
            or type(revision) is not int
            or not 0 <= revision < 2**63
        ):
            raise ValueError("invalid Room roster")
        return type(self)(self.local, layout_id, revision, self._pins(peers))

    @staticmethod
    def _pins(peers: Sequence[Introduction]) -> tuple[Peer, ...]:
        if len(peers) > 64:
            raise ValueError("oversized Room roster")
        pins = tuple(Peer.pin(p) for p in peers)
        if len({p.instance_id for p in pins}) != len(pins):
            raise ValueError("invalid roster size or duplicate store")
        if len({(p.hostname, p.port) for p in pins}) != len(pins):
            raise ValueError("duplicate Room listener")
        return pins

    def _hello(self, target: Peer) -> RoomHello:
        return RoomHello(
            self.layout_id,
            self.local.hostname,
            self.local.instance_id,
            target.instance_id,
            self.revision,
        )

    def _identify(self, hello: RoomHello) -> Peer:
        if hello.layout_id != self.layout_id or hello.target != self.local.instance_id:
            raise ValueError("wrong layout or target store")
        for peer in self.peers:
            if (
                peer.instance_id == hello.instance_id
                and peer.hostname == hello.hostname
            ):
                return peer
        raise ValueError("unknown Room peer")

    async def exchange(self, channel: Channel, target: Peer | None) -> RoomSession:
        """Check both store identities, direction, name and certificate usages."""
        if target is None:
            remote = await channel.hello()
            peer = self._identify(remote)
            if peer.instance_id >= self.local.instance_id:
                raise ValueError("unexpected Room dialer")
            expiry = channel.verify(peer)
            own = self._hello(peer)
            await channel.write(own.encode())
        else:
            expiry = channel.verify(target)
            own = self._hello(target)
            await channel.write(own.encode())
            remote = await channel.hello()
            peer = self._identify(remote)
            if peer != target or peer.instance_id <= self.local.instance_id:
                raise ValueError("unexpected Room listener")
        return RoomSession(self.local, peer, remote, own, channel, expiry)

    def inbound_limit(self) -> int:
        """Reserve one of four handshake slots if this store has a dial duty."""
        if any(peer.instance_id > self.local.instance_id for peer in self.peers):
            return 3
        return 4

    @staticmethod
    async def confirm(channel: Channel, session: RoomSession) -> None:
        """Confirm both pins and nonces after reserving the unique pair slot."""
        pair = sorted((session.local, session.peer), key=lambda peer: peer.instance_id)
        endpoints = [(p.instance_id, p.hostname, p.host, p.port) for p in pair]
        binding = json.dumps(
            [session.session_id, endpoints], separators=(",", ":")
        ).encode()
        await channel.write(binding)
        if await channel.read(RoomHello.LIMIT) != binding or not session.current():
            raise ValueError("stale Room introduction")
