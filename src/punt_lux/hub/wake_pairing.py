"""Notice a wake connection that no tool session ever shares an id with."""

from __future__ import annotations

import logging
from typing import TYPE_CHECKING, ClassVar, Self, final

if TYPE_CHECKING:
    from collections.abc import Callable

    from punt_lux.kernel.connection_id import ConnectionId

__all__ = ["WakePairing"]

logger = logging.getLogger(__name__)


@final
class WakePairing:
    """Warn once when a click could never reach a notice connection.

    The two connections are labelled separately. When the tool server's header
    is missing, its inbox is under another id and clicks fail without an error.
    """

    # Renewals allowed for the tool session to appear after the notice socket.
    PATIENCE: ClassVar[int] = 2

    _connection: ConnectionId
    _has_tools: Callable[[str], bool]
    _checks: int
    _settled: bool
    __slots__ = ("_checks", "_connection", "_has_tools", "_settled")

    def __new__(
        cls, connection: ConnectionId, has_tools: Callable[[str], bool]
    ) -> Self:
        """Watch for a tool session under ``connection``."""
        self = super().__new__(cls)
        self._connection = connection
        self._has_tools = has_tools
        self._checks = 0
        self._settled = False
        return self

    def check(self) -> None:
        """Look once; warn if the tool session is still missing after patience."""
        if self._settled:
            return
        if self._has_tools(self._connection):
            self._settled = True
            return
        self._checks += 1
        if self._checks > self.PATIENCE:
            self._settled = True
            logger.warning(
                "no lux tool session shares the wake connection %s, so a click "
                "cannot wake it; most likely the headersHelper script failed. "
                "Run /mcp there and reconnect lux. After a Hub restart this "
                "clears at the next lux tool call",
                self._connection,
            )
