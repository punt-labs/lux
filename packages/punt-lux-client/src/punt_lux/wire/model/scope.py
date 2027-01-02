"""The caller scope every operation is keyed by."""

from __future__ import annotations

from dataclasses import dataclass, field, replace
from typing import TYPE_CHECKING, Literal, Self, get_args

from punt_lux.kernel.client_host import UNOBSERVED, ClientHost
from punt_lux.kernel.connection_id import ConnectionId
from punt_lux.wire.model.terminal_origin import TerminalOrigin

if TYPE_CHECKING:
    from collections.abc import Mapping

    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.frame_generation import FrameGeneration
    from punt_lux.wire.model.ids import ElementId, SceneId
    from punt_lux.wire.model.messages.end_notices import OwedEnd

__all__ = ["ClickedWindow", "Provenance", "Scope"]

_NO_ORIGIN = TerminalOrigin.none()

# Where a scope came from, which settles both what host it carries and whether
# acting under it is the connection reaching the Hub. ``observed``: a transport
# reported the peer. ``in_process``: a caller no transport observed (library,
# stdio). ``on_behalf_of``: the Hub acting under an owner's name. ``client_side``:
# the key a remote client names its own requests under; the Hub reads the real
# scope from the transport.
Provenance = Literal["observed", "in_process", "on_behalf_of", "client_side"]


@dataclass(frozen=True, slots=True)
class ClickedWindow:
    """Hub-only context for an action originating in a placed terminal."""

    frame: str
    generation: FrameGeneration
    scene: SceneId
    element: ElementId
    room: str
    revision: int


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
    # Transport metadata only, never taken from a request header or body.
    socket_pair: tuple[int, str, int] | None = field(
        default=None, compare=False, repr=False
    )
    launch: str = field(compare=False, repr=False, default="")
    window_keys: tuple[str, ...] = field(compare=False, repr=False, default=())
    files_session: str = field(compare=False, repr=False, default="")
    clicked: ClickedWindow | None = field(compare=False, repr=False, default=None)
    provider_room: str = field(compare=False, repr=False, default="")
    _requester_origin: TerminalOrigin = field(
        compare=False, repr=False, default=_NO_ORIGIN
    )
    reader_identity: ClientIdentity | None = field(
        compare=False, repr=False, default=None
    )
    owner_end: OwedEnd | None = field(compare=False, repr=False, default=None)

    def ending(self, notice: OwedEnd) -> Self:
        """Restrict cleanup to one owner-local frame and its exact generation."""
        return replace(self, owner_end=notice)

    @classmethod
    def reader(cls, identity: ClientIdentity, host: ClientHost) -> Self:
        """Keep a REST read declaration separate from a registered owner."""
        contact = cls.observed(identity.connection_id, host)
        return replace(contact, reader_identity=identity)

    def at_window(self, clicked: ClickedWindow) -> Self:
        """Carry an internal action without turning it into client contact."""
        return replace(self, clicked=clicked)

    def for_provider(
        self, room: str, *, requester_origin: TerminalOrigin = _NO_ORIGIN
    ) -> Self:
        """Keep the requester's attribution separate from the listener's identity."""
        return replace(
            self,
            origin=_NO_ORIGIN,
            provider_room=room,
            _requester_origin=requester_origin,
        )

    @property
    def frame_origin(self) -> TerminalOrigin:
        """Only the Hub's permit can name a terminal for a Files window."""
        if self.provider_room or self.files_session:
            return self._requester_origin
        return self.origin

    def from_provider(self, token: str) -> Self:
        """Carry proof of the particular listener serving the Files request."""
        return replace(self, files_session=token)

    def with_window_keys(self, keys: str) -> Self:
        """Keep window credentials separate from Room identity and launch requests."""
        return replace(self, window_keys=tuple(keys.split(",")) if keys else ())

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

    def from_socket(self, transport: Mapping[str, object]) -> Self:
        """Bind both endpoints of this HTTP request, independent of the session."""
        match transport:
            case {
                "client": (str(host), int(port)),
                "server": (str(local), int(listener)),
            } if host == self.client_host.address:
                return replace(self, socket_pair=(port, local, listener))
            case _:
                return replace(self, socket_pair=None)

    @property
    def is_contact(self) -> bool:
        """Whether the connection itself reached the Hub through this scope."""
        return self.provenance in ("observed", "in_process")
