"""Validate a Hub facts response without confusing a process with its dial."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self

from pydantic import BaseModel, ValidationError

from punt_lux.kernel.peer_text import PeerText
from punt_lux.wire.operations.display_info import DisplayInfo

if TYPE_CHECKING:
    import http.client


class _HubFailure(BaseModel, frozen=True):
    """The body of an unsuccessful Hub reply; ``detail`` says why, if anything does."""

    detail: str = ""

    @classmethod
    def describe(cls, status: int, body: bytes) -> str:
        """Name the status, followed by the Hub's reason when the body has one."""
        try:
            detail = cls.model_validate_json(body).detail.strip()
        except ValidationError:
            detail = ""
        reason = f": {PeerText(detail).line(1000)}" if detail else ""
        return f"Hub Display probe returned HTTP {status}{reason}"


class HubDisplayFacts(DisplayInfo, frozen=True):
    """A matching process must also name the Hub connection that answered."""

    @classmethod
    def read(cls, response: http.client.HTTPResponse) -> Self:
        """Read validated facts from a successful Hub reply."""
        body = response.read(65536)
        if response.status != 200:
            raise ConnectionError(_HubFailure.describe(response.status, body))
        return cls.model_validate_json(body)

    def identity(self, pid: int) -> str | None:
        if self.pid != pid:
            return None
        if not self.hub_connection_id.name:
            raise ConnectionError("Hub does not report its Display dial; restart Hub")
        return self.hub_connection_id.name
