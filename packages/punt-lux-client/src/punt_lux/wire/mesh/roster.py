"""Versioned, bounded Display introductions for enrolled Room peers."""

from __future__ import annotations

import re
from dataclasses import dataclass
from ipaddress import ip_address, ip_network
from typing import Self, final

__all__ = ["MeshPeer", "MeshRoster"]

_PRIVATE = tuple(
    map(
        ip_network,
        (
            "10.0.0.0/8",
            "172.16.0.0/12",
            "192.168.0.0/16",
            "100.64.0.0/10",
            "fc00::/7",
            "127.0.0.0/8",
            "::1/128",
        ),
    )
)
_ID = re.compile(r"[A-Za-z0-9_-]{1,128}")
_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")
_LIMIT = 128


@final
@dataclass(frozen=True, slots=True)
class MeshPeer:
    """A durable Hub identity and the private address it explicitly offers."""

    instance_id: str
    hostname: str
    host: str
    port: int

    def __post_init__(self) -> None:
        if not _ID.fullmatch(self.instance_id):
            raise ValueError("invalid Hub instance ID")
        self._require_dns()
        self._require_private()
        if type(self.port) is not int or not 0 < self.port <= 65535:
            raise ValueError("invalid mesh port")

    def _require_dns(self) -> None:
        if (
            len(self.hostname) > 253
            or not all(_LABEL.fullmatch(part) for part in self.hostname.split("."))
            or self.hostname.replace(".", "").isdigit()
        ):
            raise ValueError("expected canonical DNS hostname")

    def _require_private(self) -> None:
        address = ip_address(self.host)
        if (
            "%" in self.host
            or len(self.host) > 45
            or not any(address in net for net in _PRIVATE)
        ):
            raise ValueError("expected a private numeric mesh endpoint")

    def to_dict(self) -> dict[str, object]:
        """Return the peer's public connection details."""
        return {
            "instance_id": self.instance_id,
            "hostname": self.hostname,
            "host": self.host,
            "port": self.port,
        }

    @classmethod
    def from_dict(cls, raw: object) -> Self:
        """Decode a complete peer without implicit string or integer conversion."""
        if not isinstance(raw, dict):
            raise ValueError("expected peer object")
        match raw:
            case {
                "instance_id": str(node),
                "hostname": str(name),
                "host": str(host),
                "port": int(port),
            } if len(raw) == 4:
                return cls(node, name, host, port)
            case _:
                raise ValueError("invalid mesh peer")


@final
@dataclass(frozen=True, slots=True)
class MeshRoster:
    """A complete, ordered replacement for one layout's last introduction."""

    layout_id: str
    revision: int
    peers: tuple[MeshPeer, ...]

    def __post_init__(self) -> None:
        if (
            not _ID.fullmatch(self.layout_id)
            or type(self.revision) is not int
            or not 0 <= self.revision < 2**63
        ):
            raise ValueError("invalid mesh layout or revision")
        self._require_unique()

    def _require_unique(self) -> None:
        if len(self.peers) > _LIMIT or len({p.instance_id for p in self.peers}) != len(
            self.peers
        ):
            raise ValueError("oversized roster or duplicate Hub")

    def admit(self, peer: MeshPeer) -> Self:
        """Add or refresh an endpoint without allowing a host to take over an ID."""
        if peer in self.peers:
            return self
        return type(self)(
            self.layout_id, self.revision + 1, (*self._others(peer), peer)
        )

    def without(self, peer: MeshPeer) -> Self:
        """Withdraw only the declaring host's own entry."""
        others = self._others(peer)
        return (
            self
            if others == self.peers
            else type(self)(self.layout_id, self.revision + 1, others)
        )

    def _others(self, peer: MeshPeer) -> tuple[MeshPeer, ...]:
        if any(
            p.instance_id == peer.instance_id and p.hostname != peer.hostname
            for p in self.peers
        ):
            raise ValueError("Hub instance belongs to a different host")
        return tuple(p for p in self.peers if p.instance_id != peer.instance_id)

    def to_dict(self) -> dict[str, object]:
        """Encode this entire snapshot for cache or transport."""
        return {
            "version": 1,
            "layout_id": self.layout_id,
            "revision": self.revision,
            "peers": [p.to_dict() for p in self.peers],
        }

    @classmethod
    def from_dict(cls, raw: object) -> Self:
        """Validate every peer before accepting a new snapshot."""
        if not isinstance(raw, dict) or len(raw) != 4:
            raise ValueError("expected roster object")
        return cls._decode(raw)

    @classmethod
    def _decode(cls, raw: dict[str, object]) -> Self:
        match raw:
            case {
                "version": int(1),
                "layout_id": str(layout),
                "revision": int(revision),
                "peers": list(peers),
            } if type(raw["version"]) is int and len(peers) <= _LIMIT:
                return cls(
                    layout, revision, tuple(MeshPeer.from_dict(p) for p in peers)
                )
            case _:
                raise ValueError("invalid mesh roster")
