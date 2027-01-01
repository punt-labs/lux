"""Keep the Hub's local maintenance capability off ordinary client requests."""

from __future__ import annotations

from typing import TYPE_CHECKING, Protocol, final, runtime_checkable

from punt_lux.client.facade import LuxClient
from punt_lux.kernel.hub_paths import HubPaths
from punt_lux.kernel.programmer_error import ProgrammerError

if TYPE_CHECKING:
    from punt_lux.client.end_server import EndServer
    from punt_lux.wire.model.client_identity import ClientIdentity


@runtime_checkable
class _Headers(Protocol):
    @property
    def headers(self) -> dict[str, str]: ...


@final
class MaintenanceClient:
    """Resolve credentials afresh when building a client after a Hub restart."""

    __slots__ = ()

    @staticmethod
    def connect(identity: ClientIdentity, ends: EndServer | None = None) -> LuxClient:
        """Attach proof only to this helper's local REST transport."""
        client = LuxClient.for_identity(identity, ends=ends)
        transport = client.sync
        if not isinstance(transport, _Headers):
            raise ProgrammerError("terminal client requires HTTP headers")
        try:
            key = (HubPaths().dir / "pty.key").read_text(encoding="ascii")
        except FileNotFoundError:
            # An older Hub has no maintenance capability. A new Hub fails closed.
            return client
        transport.headers["X-Lux-PTY-Key"] = key
        return client
