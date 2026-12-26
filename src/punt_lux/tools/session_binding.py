"""SessionBinding -- the context bindings one MCP session holds, released as one."""

from __future__ import annotations

from dataclasses import dataclass
from typing import TYPE_CHECKING, final

if TYPE_CHECKING:
    from contextvars import Token

    from punt_lux.kernel.client_host import ClientHost
    from punt_lux.wire.model.terminal_origin import TerminalOrigin

__all__ = ["SessionBinding"]


@final
@dataclass(frozen=True, slots=True)
class SessionBinding:
    """The context bindings one MCP session holds, released together."""

    key: Token[str]
    client_host: Token[ClientHost]
    origin: Token[TerminalOrigin]

    def release(self) -> None:
        """Release the bindings, the last bound first."""
        self.origin.var.reset(self.origin)
        self.client_host.var.reset(self.client_host)
        self.key.var.reset(self.key)
