"""The caller scope every operation is keyed by."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import Literal, Self, get_args

from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.terminal_origin import TerminalOrigin

__all__ = ["Provenance", "Scope"]

# Where a scope came from, which settles both what host it carries and whether
# acting under it is the connection reaching the Hub. ``observed``: a transport
# reported the peer. ``in_process``: a caller no transport observed (library,
# stdio). ``on_behalf_of``: the Hub acting under an owner's name. ``client_side``:
# the key a remote client names its own requests under; the Hub reads the real
# scope from the transport.
Provenance = Literal["observed", "in_process", "on_behalf_of", "client_side"]


@dataclass(frozen=True, slots=True)
class Scope:
    """The connection an operation acts on behalf of.

    For an MCP tool this is the session's ``ConnectionId``; it scopes owned
    scenes, subscriptions, and the publish sink of any element the tree installs.

    ``client_host``, ``provenance`` and ``origin`` are facts about the contact, not
    part of the scope's identity, so they are left out of equality and hashing: two
    scopes for one connection stay equal. Build one through a named constructor, which
    says where it came from.
    """

    connection_id: ConnectionId
    client_host: ClientHost = field(compare=False)
    provenance: Provenance = field(compare=False)
    origin: TerminalOrigin = field(compare=False, default_factory=TerminalOrigin.none)
    launch: str = field(compare=False, repr=False, default="")

    def from_click(self, launch: str) -> Self:
        """Carry an opaque reference to a Hub-side click, never a destination."""
        return replace(self, launch=launch)

    def __post_init__(self) -> None:
        if self.provenance not in get_args(Provenance):
            msg = f"unknown scope provenance {self.provenance!r}"
            raise ValueError(msg)
        if (self.provenance == "observed") != self.client_host.observed:
            msg = (
                f"a {self.provenance!r} scope cannot carry host "
                f"{self.client_host!r}: only an observed scope has one"
            )
            raise ValueError(msg)

    @classmethod
    def observed(cls, connection_id: ConnectionId, client_host: ClientHost) -> Self:
        """Create a scope using the observed transport peer.

        A transport that reported no peer is an in-process caller, whatever the
        door called it.
        """
        if not client_host.observed:
            return cls.in_process(connection_id)
        return cls(connection_id, client_host, "observed")

    @classmethod
    def in_process(cls, connection_id: ConnectionId) -> Self:
        """Create a scope for a caller not observed by the transport."""
        return cls(connection_id, UNOBSERVED, "in_process")

    @classmethod
    def on_behalf_of(cls, owner: ConnectionId) -> Self:
        """Create a Hub-internal scope under the named owner without a contact."""
        return cls(owner, UNOBSERVED, "on_behalf_of")

    @classmethod
    def client_side(cls, connection_id: ConnectionId) -> Self:
        """Create a request scope for a remote client without claiming a contact."""
        return cls(connection_id, UNOBSERVED, "client_side")

    def from_terminal(self, origin: TerminalOrigin) -> Self:
        """Return this scope as contacted from the terminal ``origin``."""
        return replace(self, origin=origin)

    @property
    def is_contact(self) -> bool:
        """Whether the connection itself reached the Hub through this scope."""
        return self.provenance in ("observed", "in_process")
