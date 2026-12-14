"""GraceSetting — the owned-frame grace period the Hub is running with."""

from __future__ import annotations

from typing import TYPE_CHECKING, Self, final

if TYPE_CHECKING:
    from punt_lux.hub.grace_period import GracePeriod

__all__ = ["GraceSetting"]


@final
class GraceSetting:
    """Hold the period an owned frame outlives its owner's last leg.

    The store is built when the process imports, before the Hub has read its
    operator's environment. The Hub's start calls :meth:`use` once, before it
    accepts a connection, so no departure is being armed while the period changes.
    """

    _period: GracePeriod
    __slots__ = ("_period",)

    def __new__(cls, period: GracePeriod) -> Self:
        self = super().__new__(cls)
        self._period = period
        return self

    def use(self, period: GracePeriod) -> None:
        """Arm departures from now on with ``period``.

        Call it once, before the Hub accepts a connection: departures are armed
        under the store's write lock only after a connection exists, so the
        period never changes while one is being armed.
        """
        self._period = period

    @property
    def seconds(self) -> float:
        """Return the period in seconds."""
        return self._period.seconds
