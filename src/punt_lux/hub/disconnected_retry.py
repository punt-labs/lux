"""DisconnectedRetry — paces and logs the replicator's never-connected wait.

The one thing HubReplicator's disconnected branch needs, bundled: a backoff
that grows toward a slow, minute-scale cap, a wait that any reconnect can
break early, and a log line that states why the display is not connected, at
intervals instead of once per cycle.
"""

from __future__ import annotations

import logging
from typing import Protocol, Self, final, runtime_checkable

from punt_lux.hub.backoff_config import BackoffConfig
from punt_lux.hub.reconnect_wait import ReconnectWait
from punt_lux.hub.respawn_backoff import RespawnBackoff
from punt_lux.kernel.first_report import FirstReport
from punt_lux.kernel.peer_text import PeerText

logger = logging.getLogger(__name__)

__all__ = ["DisconnectedRetry", "ReconnectWaiter"]

_LOG_LIMIT = 300  # the longest cause written to one log line


@runtime_checkable
class ReconnectWaiter(Protocol):
    """The two capabilities ``wait`` needs — narrower than ``ClientProvider``."""

    @property
    def reconnect_generation(self) -> int:
        """Return the current reconnect generation, snapshot before a dial."""
        ...

    def wait_for_reconnect(self, wait: ReconnectWait) -> bool:
        """Block up to ``wait.timeout``s for a reconnect after ``wait.since_gen``."""
        ...


@final
class DisconnectedRetry:
    """Paces the wait while no display is connected, and says why it is not."""

    _config: BackoffConfig
    _backoff: RespawnBackoff
    _causes: FirstReport
    __slots__ = ("_backoff", "_causes", "_config")

    def __new__(cls, config: BackoffConfig) -> Self:
        self = super().__new__(cls)
        self._config = config
        self._backoff = RespawnBackoff(config)
        # A Display switched off on purpose lands here too, so this is not a warning.
        self._causes = FirstReport(logger, level=logging.INFO)
        return self

    @classmethod
    def paced(cls, *, base_delay: float, max_delay: float) -> Self:
        """Back off by doubling from ``base_delay`` up to ``max_delay``."""
        return cls(BackoffConfig(base_delay=base_delay, max_delay=max_delay))

    @property
    def current_delay(self) -> float:
        """Return the pending retry delay, in seconds (design §9)."""
        return self._backoff.current_delay

    def wait(
        self, clients: ReconnectWaiter, *, since_gen: int, cause: Exception
    ) -> None:
        """Wait for the retry delay or a newer reconnect, then increase the delay.

        The caller snapshots ``since_gen`` BEFORE its own dial attempt, so a reconnect
        racing that attempt is never missed.
        """
        delay = self._backoff.note_respawn()
        shown = PeerText(str(cause)).line(_LOG_LIMIT)
        self._causes.report(
            shown, "display not connected: %s; retrying in %.1fs", shown, delay
        )
        clients.wait_for_reconnect(ReconnectWait(since_gen, delay))

    def reset(self) -> None:
        """Reset backoff only after a clean send, not merely a successful dial."""
        self._backoff = RespawnBackoff(self._config)
        self._causes.recovered()
