"""DialRef -- what whoever must say which dial failed may ask of it.

A dial also names the :class:`DisplayProcess` it reached, since a late verdict and
a kill are both about one process, not about a socket path.

A failed request names its dial by handing back something that satisfies this, and
the retirement it asks for is made in the connection that owns the dial; the name
carries no socket, no write and no read. The generation makes its own
(:class:`~punt_lux.hub.generation_ref.GenerationRef`); a test double satisfies
the same shape without being one.
"""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, Protocol, Self, final

from punt_lux.kernel.socket_owner import SocketOwner

if TYPE_CHECKING:
    import socket

    from punt_lux.hub.connection_closed import RetireCause
    from punt_lux.hub.display_connection import DisplayConnection

__all__ = ["UNNAMED", "DialRef", "DisplayProcess"]


@final
@dataclass(frozen=True, slots=True)
class DisplayProcess:
    """The process behind a dial, as far as the operating system will say.

    Unknown on a TLS dial and on a peer already closed. An unknown process is
    neither the same as another nor a replacement for it: nothing is proven.
    """

    # PY-TS-14 OK: None is the OS declining to name the peer.
    pid: int | None = None

    @classmethod
    def behind(cls, sock: socket.socket) -> Self:
        """Read the process at the far end of a connected socket."""
        return cls(SocketOwner.peer_pid_of(sock))

    def is_same_as(self, other: DisplayProcess) -> bool:
        """Whether both are known to be one process."""
        return self.pid is not None and self.pid == other.pid

    def replaces(self, earlier: DisplayProcess) -> bool:
        """Whether both are known and this is a different process."""
        return None not in (self.pid, earlier.pid) and self.pid != earlier.pid


UNNAMED = DisplayProcess()  # the process nobody could name


class DialRef(Protocol):
    """One dial, named: how it ended, whether its Display is local, and retiring it."""

    @property
    # PY-TS-14 OK: None until a cause is recorded for the dial's end.
    def ended(self) -> RetireCause | None:
        """The cause recorded for this dial's end; ``None`` while none is."""
        ...

    @property
    def connection_id(self) -> str:
        """Name this dial within this Hub process lifetime."""
        ...

    @property
    def process(self) -> DisplayProcess:
        """The Display process this dial reached."""
        ...

    def reaches_local_display(self) -> bool:
        """Whether the Display behind this dial is this host's own."""
        ...

    def retire_in(self, connection: DisplayConnection, *, cause: RetireCause) -> bool:
        """End this dial in ``connection`` if it is still the current one."""
        ...
