"""Attribution recorded by the Hub for one frame lifetime."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from pydantic import BaseModel, ConfigDict, Field

from punt_lux.kernel.local_host import LocalHost

if TYPE_CHECKING:
    from punt_lux.wire.model.client_identity import ClientIdentity
    from punt_lux.wire.model.scope import Scope


class FrameProvenance(BaseModel):
    """Public publisher facts, independent of the frame body and placement."""

    model_config = ConfigDict(frozen=True, extra="forbid", strict=True)

    host: str
    client: str
    passive: bool
    project: str | None = Field(default=None, exclude_if=lambda value: value is None)

    @classmethod
    def unidentified(cls, scope: Scope) -> Self:
        """Attribute an unnamed connection without exposing its session key."""
        address = scope.client_host.address
        host = LocalHost.canonical(address) if address else LocalHost.name()
        return cls(host=host, client="unidentified", passive=False)

    @classmethod
    def published_by(cls, identity: ClientIdentity, *, passive: bool) -> Self:
        """Keep the project label without exposing a checkout path."""
        return cls(
            host=identity.host,
            client="luxd-pty" if identity.is_terminal_daemon else identity.name,
            project=identity.project_name if identity.repo else None,
            passive=passive,
        )
